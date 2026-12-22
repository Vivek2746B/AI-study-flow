<div align="center">

<h1>AI Study Concierge</h1>

<p>Upload your notes. It tests you first, then teaches you at the level you actually turned out to be.</p>

<p>
  <img src="https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white" />
  <img src="https://img.shields.io/badge/Streamlit-FF4B4B?style=flat-square&logo=streamlit&logoColor=white" />
  <img src="https://img.shields.io/badge/Gemini-8E75B2?style=flat-square&logo=googlegemini&logoColor=white" />
  <img src="https://img.shields.io/badge/Rich-000000?style=flat-square&logo=gnubash&logoColor=white" />
</p>

</div>

---

## The Idea

Most study tools summarise a topic and hand you the same flashcards regardless
of what you already know. This one checks first.

1. **Give it material** - a PDF of your notes, a Wikipedia topic, or just a question.
2. **Say how well you know it** - beginner, intermediate or advanced. A starting guess.
3. **Sit a 5 question diagnostic** built from that exact material.
4. **It works out your real level** from how you did, not from what you claimed.
5. **The study pack adapts.** Score well and the explanations get lean and
   technical, because you clearly do not need the groundwork. Struggle, and you
   get first principles, analogies and more worked detail. Either way, the pack
   spends its space on the concepts you got **wrong**.
6. **Flashcards, then a final quiz** - fresh questions, not the diagnostic
   again, weighted towards your weak spots.
7. **Reattempt the quiz** as often as you like. Your best score is kept.

## How the Level Is Decided

Your chosen difficulty sets the starting point. The diagnostic then moves it:

| Diagnostic score | Effect |
|---|---|
| 4-5 out of 5 | One level up - concise, technical, no basics |
| 2-3 out of 5 | Stays where you put it |
| 0-1 out of 5 | One level down - first principles and analogies |

The concepts you missed are passed into the next prompt by name, so the
summary, flashcards and final quiz all lean towards them.

## Run It

```bash
git clone https://github.com/Vivek2746B/AI-study-flow.git
cd AI-study-flow
pip install -r requirements.txt
```

**Streamlit app (the main front end):**

```bash
python -m streamlit run app.py
```

Then open `http://localhost:8501` and **paste your Gemini API key into the box
in the sidebar**. That is all the setup there is. A free key comes from
[Google AI Studio](https://aistudio.google.com/app/apikey).

**Terminal version, same flow:**

```bash
python main.py
```

It asks for the key on startup if one is not already configured.

### Where the key can come from

The app looks in this order and uses the first one it finds:

| Source | When to use it |
|---|---|
| The sidebar box | Normal use, and anyone trying your deployed app |
| `.streamlit/secrets.toml` | Deployed on Streamlit Community Cloud |
| `GEMINI_API_KEY` in a `.env` file | So you are not retyping it while developing |

A key typed into the sidebar is held only for that browser session and is never
written to disk. Requests are billed to whichever key is in use, so if you share
the app, each person should bring their own.

## Project Structure

```text
AI-study-flow/
|- app.py             # Streamlit front end
|- main.py            # Terminal front end, same flow
|- tools.py           # The engine: sources, prompts, levels, validation
|- check_models.py    # Helper: lists the Gemini models your key can use
|- requirements.txt
|- .env               # Optional API key for development, not committed
`- sessions/          # One JSON file per study session, not committed
```

## Notes on the Engine

- **Real JSON, not scraped text.** Every model call sets
  `response_mime_type: application/json`, so the response is parsed directly
  rather than having code fences stripped off a string.
- **One retry, then a clear error.** A malformed or incomplete response is
  retried once before the app gives up, and the failure is explained rather
  than raising a `KeyError` deep in the UI.
- **Answers are matched loosely.** `A) Paris`, `Paris` and `a. paris` all count
  as the same answer, so the quiz does not mark everything wrong when the model
  leaves the letter prefix off.
- **Malformed questions are dropped** before they reach the screen, so a single
  bad item never takes down the quiz.
- **Scanned PDFs are rejected politely.** If almost no text comes out, it says
  so instead of generating a study pack from nothing.

## Known Limitations

- Scanned or image-only PDFs are not supported. There is no OCR step.
- Source material is capped at 15,000 characters, so only the start of a long
  PDF is used.
- Flashcards are shown in a fixed order. There is no spaced repetition yet.
- Sessions are saved to disk but nothing reads them back in.

---

<div align="center">

Built by <a href="https://github.com/Vivek2746B">Vivek S Nair</a>

</div>
