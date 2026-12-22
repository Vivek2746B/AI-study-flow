"""
tools.py - the engine behind AI Study Concierge.

Responsibilities:
  1. Get source material (PDF, Wikipedia, or straight from the model).
  2. Build a short diagnostic quiz from that material.
  3. Work out the right teaching level from how the diagnostic went.
  4. Build a study pack (summary, flashcards, final quiz) pitched at that level.

Every model call goes through _generate_json, which asks Gemini for real JSON,
validates the shape, and retries once before giving up.
"""

import os
import json
import datetime

import google.generativeai as genai
import wikipedia
from pypdf import PdfReader
from dotenv import load_dotenv

load_dotenv()

MODEL_NAME = "gemini-2.5-flash"
MAX_SOURCE_CHARS = 15000


class StudyFlowError(Exception):
    """Raised when something goes wrong that the user needs to see."""


# A key supplied at runtime (typed into the app, or passed in by a script).
# It takes priority over the environment, so the app works without a .env file.
_RUNTIME_KEY = None


def set_api_key(key):
    """Store a key given at runtime. Pass None or "" to clear it."""
    global _RUNTIME_KEY
    _RUNTIME_KEY = (key or "").strip() or None
    return _RUNTIME_KEY


def get_api_key():
    """The key in use: one given at runtime first, then the environment."""
    return _RUNTIME_KEY or (os.getenv("GEMINI_API_KEY") or "").strip() or None


def has_api_key():
    """True when a key is available, without raising. Handy for the UI."""
    return bool(get_api_key())


def ensure_api_key():
    """Check the key before anything else, so failures are obvious."""
    key = get_api_key()
    if not key:
        raise StudyFlowError(
            "No Gemini API key found. Either paste one into the box in the app, "
            "or create a file named .env next to this script containing:\n\n"
            "    GEMINI_API_KEY=your_key_here\n\n"
            "A free key comes from https://aistudio.google.com/"
        )
    genai.configure(api_key=key)
    return key


# ---------------------------------------------------------------- sources

def read_pdf_content(file_like_or_path):
    """Pull text out of a PDF. Accepts a path or an uploaded file object."""
    try:
        reader = PdfReader(file_like_or_path)
    except FileNotFoundError:
        raise StudyFlowError("That PDF could not be found.")
    except Exception as exc:
        raise StudyFlowError("That PDF could not be read: " + str(exc))

    pages = []
    for page in reader.pages:
        pages.append(page.extract_text() or "")
    text = "\n".join(pages).strip()

    if len(text) < 200:
        raise StudyFlowError(
            "Almost no text came out of that PDF. It is probably a scan of "
            "images rather than real text, which this app cannot read yet."
        )
    return text[:MAX_SOURCE_CHARS]


def fetch_wikipedia_content(topic):
    """Look the topic up on Wikipedia."""
    try:
        page = wikipedia.page(topic, auto_suggest=False)
        return page.content[:MAX_SOURCE_CHARS]
    except wikipedia.exceptions.PageError:
        raise StudyFlowError("Wikipedia has no page called '" + topic + "'.")
    except wikipedia.exceptions.DisambiguationError as exc:
        options = ", ".join(exc.options[:4])
        raise StudyFlowError("That topic is ambiguous. Try one of: " + options)
    except Exception as exc:
        raise StudyFlowError("Wikipedia lookup failed: " + str(exc))


def fetch_gemini_content(question):
    """Ask the model to write the source material itself."""
    ensure_api_key()
    model = genai.GenerativeModel(MODEL_NAME)
    prompt = (
        "Write a thorough, factual explanation of the topic or question below. "
        "Aim for enough depth that flashcards and a quiz could be built from it. "
        "Plain prose, no preamble.\n\nTopic: " + question
    )
    try:
        response = model.generate_content(prompt)
    except Exception as exc:
        raise StudyFlowError("The model call failed: " + str(exc))

    text = (getattr(response, "text", "") or "").strip()
    if not text:
        raise StudyFlowError("The model returned nothing for that topic.")
    return text[:MAX_SOURCE_CHARS]


# ---------------------------------------------------------------- model I/O

def _generate_json(prompt, required_keys, attempts=2):
    """
    Ask Gemini for JSON and hand back a validated dict.

    Uses response_mime_type so the model returns real JSON instead of a
    fenced code block, which removes the need to strip backticks by hand.
    Retries once, then raises.
    """
    ensure_api_key()
    model = genai.GenerativeModel(MODEL_NAME)
    last_error = None

    for attempt in range(attempts):
        try:
            response = model.generate_content(
                prompt,
                generation_config={
                    "response_mime_type": "application/json",
                    "temperature": 0.4,
                },
            )
            raw = (getattr(response, "text", "") or "").strip()

            # Belt and braces: strip a fence if an older model adds one anyway.
            if raw.startswith("```"):
                raw = raw.split("```")[1]
                if raw.startswith("json"):
                    raw = raw[4:]
                raw = raw.strip()

            data = json.loads(raw)
            missing = [k for k in required_keys if k not in data]
            if missing:
                raise ValueError("response was missing: " + ", ".join(missing))
            return data

        except Exception as exc:
            last_error = exc
            if attempt + 1 < attempts:
                continue

    raise StudyFlowError(
        "The model did not return usable data after "
        + str(attempts) + " tries. Last problem: " + str(last_error)
    )


def _clean_questions(raw_questions, expected=5):
    """Keep only well formed questions, so the UI never hits a missing key."""
    cleaned = []
    for item in raw_questions or []:
        if not isinstance(item, dict):
            continue
        question = str(item.get("question", "")).strip()
        options = [str(o).strip() for o in (item.get("options") or []) if str(o).strip()]
        answer = str(item.get("correct_answer", "")).strip()
        if not question or len(options) < 2 or not answer:
            continue
        # Make sure the stated answer is actually one of the options.
        if not any(answer_matches(answer, opt) for opt in options):
            options = options + [answer]
        cleaned.append({
            "question": question,
            "options": options,
            "correct_answer": answer,
            "explanation": str(item.get("explanation", "")).strip()
                            or "No explanation was provided.",
        })
        if len(cleaned) == expected:
            break
    return cleaned


def answer_matches(given, correct):
    """
    Compare an answer to the correct one without trusting the format.

    Handles 'A) Paris' vs 'Paris' vs 'a. paris' - the original code took the
    first character as the letter, which broke whenever the model left the
    letter prefix off and marked every answer wrong.
    """
    def normalise(value):
        text = str(value or "").strip().lower()
        for sep in (")", ".", ":", "-"):
            head, found, tail = text.partition(sep)
            if found and len(head.strip()) <= 2 and tail.strip():
                text = tail
                break
        return " ".join(text.split())

    return normalise(given) == normalise(correct)


# ---------------------------------------------------------------- levels

LEVELS = ["beginner", "intermediate", "advanced"]

LEVEL_STYLE = {
    "beginner": (
        "Explain from first principles. Use everyday analogies, short "
        "sentences and define every term the first time it appears."
    ),
    "intermediate": (
        "Assume the basics are known. Balance plain explanation with correct "
        "terminology, and show how the ideas connect."
    ),
    "advanced": (
        "Assume strong background knowledge. Be concise and technical, skip "
        "the basics, and focus on nuance, edge cases and precise terms."
    ),
}


def resolve_level(chosen, score, total):
    """
    Blend what the user asked for with how they actually did.

    The chosen difficulty sets the starting point; a strong or weak
    diagnostic shifts it one step. Scoring well means the explanations get
    leaner, because the groundwork clearly is not needed.
    """
    chosen = chosen if chosen in LEVELS else "intermediate"
    index = LEVELS.index(chosen)

    if total:
        ratio = score / float(total)
        if ratio >= 0.8:
            index = min(index + 1, len(LEVELS) - 1)
        elif ratio <= 0.4:
            index = max(index - 1, 0)

    return LEVELS[index]


# ---------------------------------------------------------------- generation

def generate_diagnostic_quiz(content_text, count=5):
    """Five questions used to gauge what the user already knows."""
    prompt = (
        "You are setting a short diagnostic test on the material below, to "
        "find out how much the student already knows before teaching them.\n\n"
        "Write exactly " + str(count) + " multiple choice questions. Spread them "
        "across easy, moderate and hard so the result separates a beginner from "
        "someone confident. Give four options each, exactly one correct.\n\n"
        "Return JSON only, in this shape:\n"
        '{"questions": [{"question": "...", "options": ["A) ...", "B) ...", '
        '"C) ...", "D) ..."], "correct_answer": "A) ...", '
        '"explanation": "why this is right", "concept": "the idea being tested"}]}'
        "\n\nMATERIAL:\n" + content_text
    )
    data = _generate_json(prompt, ["questions"])
    questions = _clean_questions(data.get("questions"), expected=count)
    if not questions:
        raise StudyFlowError("No usable diagnostic questions came back.")
    return questions


def generate_study_pack(content_text, level, weak_concepts=None, strong_concepts=None):
    """
    Build the summary, flashcards and final quiz, pitched at `level`.

    weak_concepts and strong_concepts come from the diagnostic, so the pack
    spends its space on what the student got wrong.
    """
    weak = ", ".join(weak_concepts or []) or "nothing in particular"
    strong = ", ".join(strong_concepts or []) or "nothing in particular"

    prompt = (
        "You are a tutor preparing a study pack from the material below.\n\n"
        "TEACHING LEVEL: " + level.upper() + "\n"
        "STYLE: " + LEVEL_STYLE[level] + "\n\n"
        "The student has just sat a diagnostic test.\n"
        "They struggled with: " + weak + "\n"
        "They were comfortable with: " + strong + "\n\n"
        "Give more room and more worked detail to what they struggled with. "
        "Cover what they already know briefly, as a reminder rather than a "
        "lesson. Write 6 flashcards and 5 fresh multiple choice questions. "
        "The questions must be new, not copies of the diagnostic, and must "
        "lean towards the weak areas.\n\n"
        "Return JSON only, in this shape:\n"
        '{"topic_title": "...", "level_note": "one line on how this pack was '
        'pitched and why", "summary": "markdown allowed", '
        '"flashcards": [{"front": "term or question", "back": "answer"}], '
        '"quiz": [{"question": "...", "options": ["A) ...", "B) ...", "C) ...", '
        '"D) ..."], "correct_answer": "A) ...", "explanation": "...", '
        '"concept": "..."}]}'
        "\n\nMATERIAL:\n" + content_text
    )

    data = _generate_json(prompt, ["summary", "flashcards", "quiz"])

    flashcards = []
    for card in data.get("flashcards") or []:
        if isinstance(card, dict) and card.get("front") and card.get("back"):
            flashcards.append({"front": str(card["front"]).strip(),
                               "back": str(card["back"]).strip()})

    return {
        "topic_title": str(data.get("topic_title") or "Your study pack").strip(),
        "level_note": str(data.get("level_note") or "").strip(),
        "summary": str(data.get("summary") or "No summary was returned.").strip(),
        "flashcards": flashcards,
        "quiz": _clean_questions(data.get("quiz"), expected=5),
        "level": level,
    }


def generate_study_material(content_text, difficulty="intermediate"):
    """Kept so the command line version keeps working. No diagnostic step."""
    level = difficulty if difficulty in LEVELS else "intermediate"
    return generate_study_pack(content_text, level)


# ---------------------------------------------------------------- saving

def save_results(data, folder="sessions"):
    """Save each session to its own dated file instead of overwriting one."""
    try:
        os.makedirs(folder, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
        path = os.path.join(folder, "study_" + stamp + ".json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, ensure_ascii=False)
        return path
    except Exception:
        return None
