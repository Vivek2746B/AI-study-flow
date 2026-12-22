"""
app.py - Streamlit front end for AI Study Concierge.

The flow, in order:
  1. Pick a source: a PDF you upload, a Wikipedia topic, or a question.
  2. Pick a starting difficulty.
  3. Sit a 5 question diagnostic built from that material.
  4. Get a study pack pitched at how you actually did, not just what you picked.
  5. Work through the flashcards, then sit the final quiz.
  6. Reattempt the final quiz as many times as you like.
"""

import streamlit as st

import tools

st.set_page_config(page_title="AI Study Concierge", page_icon="::", layout="centered")

STAGES = ["source", "diagnostic", "study"]


def init_state():
    defaults = {
        "stage": "source",
        "content": None,
        "source_label": "",
        "chosen_level": "intermediate",
        "diagnostic": [],
        "diagnostic_answers": {},
        "diagnostic_score": None,
        "pack": None,
        "quiz_answers": {},
        "quiz_submitted": False,
        "quiz_attempts": 0,
        "best_score": None,
        "error": None,
        "api_key": "",
    }
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)


def reset_all():
    """Clear the session but keep the API key the user typed in."""
    saved_key = st.session_state.get("api_key", "")
    for key in list(st.session_state.keys()):
        del st.session_state[key]
    init_state()
    st.session_state.api_key = saved_key
    tools.set_api_key(saved_key)


init_state()

st.title("AI Study Concierge")
st.caption(
    "Upload a PDF or pick a topic. It tests you first, then teaches you at "
    "the level you actually turned out to be."
)

# ----------------------------------------------------------- API key

def api_key_sidebar():
    """
    Let the user paste their own Gemini key.

    Order of preference: what they type here, then Streamlit secrets (used when
    this is deployed), then a GEMINI_API_KEY in a .env file. Typing a key is
    enough on its own, so no .env file is needed to run the app.
    """
    secret_key = ""
    try:
        secret_key = st.secrets.get("GEMINI_API_KEY", "")
    except Exception:
        secret_key = ""

    with st.sidebar:
        st.header("Gemini API key")

        typed = st.text_input(
            "Paste your key",
            value=st.session_state.api_key,
            type="password",
            placeholder="AIza...",
            help="Kept only for this browser session. It is never saved to disk.",
        )
        st.session_state.api_key = typed

        tools.set_api_key(typed or secret_key)

        if typed:
            st.success("Using the key you entered.")
        elif secret_key:
            st.info("Using the key from this app's secrets.")
        elif tools.has_api_key():
            st.info("Using GEMINI_API_KEY from your .env file.")
        else:
            st.warning("No key yet. Paste one above to start.")

        st.markdown(
            "Get a free key from "
            "[Google AI Studio](https://aistudio.google.com/app/apikey)."
        )
        st.caption(
            "Requests are billed to whichever key is in use, so if you are "
            "sharing this app, each person should bring their own."
        )


api_key_sidebar()

# Progress across the three stages.
current = STAGES.index(st.session_state.stage)
st.progress((current + 1) / len(STAGES),
            text="Step " + str(current + 1) + " of " + str(len(STAGES)))

if st.session_state.error:
    st.error(st.session_state.error)
    st.session_state.error = None


# ----------------------------------------------------------- 1. source

if st.session_state.stage == "source":
    st.subheader("1. What are we studying?")

    source_type = st.radio(
        "Where should the material come from?",
        ["Upload a PDF", "Search a topic on Wikipedia", "Ask a question"],
        index=0,
    )

    uploaded = None
    text_input = ""

    if source_type == "Upload a PDF":
        uploaded = st.file_uploader("Your notes or textbook chapter", type=["pdf"])
    elif source_type == "Search a topic on Wikipedia":
        text_input = st.text_input("Topic", placeholder="Machine learning")
    else:
        text_input = st.text_input("Question", placeholder="Explain quantum entanglement")

    st.session_state.chosen_level = st.select_slider(
        "How well do you know this already?",
        options=tools.LEVELS,
        value=st.session_state.chosen_level,
        format_func=lambda v: v.capitalize(),
    )
    st.caption(
        "This is a starting point only. The diagnostic in the next step can "
        "move it up or down."
    )

    ready = tools.has_api_key()
    if not ready:
        st.warning(
            "Add your Gemini API key in the sidebar on the left before starting."
        )

    if st.button("Build my diagnostic", type="primary",
                 use_container_width=True, disabled=not ready):
        try:
            with st.spinner("Reading the material..."):
                if source_type == "Upload a PDF":
                    if not uploaded:
                        raise tools.StudyFlowError("Choose a PDF first.")
                    content = tools.read_pdf_content(uploaded)
                    label = uploaded.name
                elif source_type == "Search a topic on Wikipedia":
                    if not text_input.strip():
                        raise tools.StudyFlowError("Type a topic first.")
                    content = tools.fetch_wikipedia_content(text_input.strip())
                    label = text_input.strip()
                else:
                    if not text_input.strip():
                        raise tools.StudyFlowError("Type a question first.")
                    content = tools.fetch_gemini_content(text_input.strip())
                    label = text_input.strip()

            with st.spinner("Writing five questions to see what you know..."):
                questions = tools.generate_diagnostic_quiz(content)

            st.session_state.content = content
            st.session_state.source_label = label
            st.session_state.diagnostic = questions
            st.session_state.stage = "diagnostic"
            st.rerun()

        except tools.StudyFlowError as exc:
            st.session_state.error = str(exc)
            st.rerun()


# ----------------------------------------------------------- 2. diagnostic

elif st.session_state.stage == "diagnostic":
    st.subheader("2. Quick check: what do you already know?")
    st.caption(
        "Five questions on " + st.session_state.source_label + ". Answer honestly, "
        "there is no score to protect. This decides how the material is taught."
    )

    with st.form("diagnostic_form"):
        for index, question in enumerate(st.session_state.diagnostic):
            st.markdown("**Q" + str(index + 1) + ". " + question["question"] + "**")
            st.radio(
                "Answer",
                question["options"],
                key="diag_" + str(index),
                index=None,
                label_visibility="collapsed",
            )
            st.divider()

        submitted = st.form_submit_button(
            "Submit and build my study pack", type="primary", use_container_width=True
        )

    if submitted:
        unanswered = [
            i for i in range(len(st.session_state.diagnostic))
            if st.session_state.get("diag_" + str(i)) is None
        ]
        if unanswered:
            st.warning("Please answer every question before submitting.")
        else:
            score = 0
            weak, strong = [], []
            for index, question in enumerate(st.session_state.diagnostic):
                given = st.session_state.get("diag_" + str(index))
                correct = tools.answer_matches(given, question["correct_answer"])
                concept = question.get("concept") or question["question"]
                if correct:
                    score += 1
                    strong.append(concept)
                else:
                    weak.append(concept)

            total = len(st.session_state.diagnostic)
            level = tools.resolve_level(st.session_state.chosen_level, score, total)
            st.session_state.diagnostic_score = score

            try:
                with st.spinner("Building a pack pitched at " + level + "..."):
                    pack = tools.generate_study_pack(
                        st.session_state.content, level, weak, strong
                    )
                st.session_state.pack = pack
                tools.save_results({
                    "source": st.session_state.source_label,
                    "chosen_level": st.session_state.chosen_level,
                    "diagnostic_score": score,
                    "resolved_level": level,
                    "pack": pack,
                })
                st.session_state.stage = "study"
                st.rerun()
            except tools.StudyFlowError as exc:
                st.session_state.error = str(exc)
                st.rerun()


# ----------------------------------------------------------- 3. study

elif st.session_state.stage == "study":
    pack = st.session_state.pack
    score = st.session_state.diagnostic_score
    total = len(st.session_state.diagnostic)

    st.subheader("3. " + pack["topic_title"])

    left, right = st.columns(2)
    left.metric("Diagnostic", str(score) + " / " + str(total))
    right.metric("Pitched at", pack["level"].capitalize())

    if pack["level_note"]:
        st.info(pack["level_note"])

    summary_tab, cards_tab, quiz_tab = st.tabs(["Summary", "Flashcards", "Final quiz"])

    with summary_tab:
        st.markdown(pack["summary"])

    with cards_tab:
        if not pack["flashcards"]:
            st.write("No flashcards came back for this topic.")
        for index, card in enumerate(pack["flashcards"]):
            with st.expander(str(index + 1) + ". " + card["front"]):
                st.markdown(card["back"])

    with quiz_tab:
        questions = pack["quiz"]

        if not questions:
            st.write("No quiz questions came back for this topic.")
        elif not st.session_state.quiz_submitted:
            with st.form("quiz_form"):
                for index, question in enumerate(questions):
                    st.markdown("**Q" + str(index + 1) + ". " + question["question"] + "**")
                    st.radio(
                        "Answer",
                        question["options"],
                        key="quiz_" + str(index),
                        index=None,
                        label_visibility="collapsed",
                    )
                    st.divider()
                finish = st.form_submit_button(
                    "Submit answers", type="primary", use_container_width=True
                )

            if finish:
                missing = [
                    i for i in range(len(questions))
                    if st.session_state.get("quiz_" + str(i)) is None
                ]
                if missing:
                    st.warning("Please answer every question before submitting.")
                else:
                    st.session_state.quiz_submitted = True
                    st.session_state.quiz_attempts += 1
                    st.rerun()
        else:
            correct_count = 0
            for index, question in enumerate(questions):
                given = st.session_state.get("quiz_" + str(index))
                is_right = tools.answer_matches(given, question["correct_answer"])
                if is_right:
                    correct_count += 1

                st.markdown("**Q" + str(index + 1) + ". " + question["question"] + "**")
                if is_right:
                    st.success("Correct - " + str(given))
                else:
                    st.error("You chose: " + str(given))
                    st.write("Correct answer: " + question["correct_answer"])
                st.caption(question["explanation"])
                st.divider()

            best = st.session_state.best_score
            st.session_state.best_score = (
                correct_count if best is None else max(best, correct_count)
            )

            a, b, c = st.columns(3)
            a.metric("This attempt", str(correct_count) + " / " + str(len(questions)))
            b.metric("Best so far", str(st.session_state.best_score) + " / " + str(len(questions)))
            c.metric("Attempts", st.session_state.quiz_attempts)

            if st.button("Reattempt this quiz", use_container_width=True):
                for index in range(len(questions)):
                    st.session_state.pop("quiz_" + str(index), None)
                st.session_state.quiz_submitted = False
                st.rerun()

    st.divider()
    if st.button("Study something else", use_container_width=True):
        reset_all()
        st.rerun()
