# AI Study Buddy & Exam Helper (PS-02 – AI & Education)

> **Study Smarter. Prepare Better. Achieve More.**

A full-stack educational SaaS web application built with **Flask**, **SQLite**, **PyMuPDF**, **HTML5/CSS3**, and **Vanilla JavaScript**. Students can register private accounts, upload lecture PDFs, generate structured notes, practice B.Tech 2-mark questions, take randomized MCQ quizzes, manage unit-wise quick revision checklists, use voice reader & smart dictation, and analyse exam answers.

---

## Project Structure

```text
AI_StudyBuddy/
├── app.py                     # Flask application factory, pages, and protected REST APIs
├── requirements.txt           # Python dependencies
├── .env                       # Local environment config (gitignored)
├── .env.example               # Example environment configuration
├── README.md                  # Documentation and setup guide
├── database/
│   ├── __init__.py
│   ├── database.db            # SQLite database (auto-initialized on startup)
│   └── db_init.py             # Schema creation (10 tables) & progress sync helpers
├── templates/
│   ├── base.html              # Base layout, theme init, CSRF meta, shared scripts
│   ├── index.html             # Landing page
│   ├── register.html          # Student registration page
│   ├── login.html             # Student login page
│   └── dashboard.html         # Protected 8-module student workspace & welcome modal
├── static/
│   ├── css/
│   │   └── style.css          # Purple / Indigo / Blue / White Light & Dark theme
│   └── js/
│       ├── script.js          # Shared Fetch API, CSRF, markdown, theme & greeting helpers
│       ├── auth.js            # Registration & login validation handlers
│       └── dashboard.js       # All 8 modules, Quick Revision Checklist & Voice APIs
├── services/
│   ├── __init__.py
│   ├── ai_service.py          # Secure env-based AI client + clearly labelled DEMO MODE
│   └── pdf_service.py         # PyMuPDF validation, security checks & text extraction
├── utils/
│   ├── __init__.py
│   └── auth.py                # Werkzeug hashing, validation, CSRF & session guards
├── uploads/                   # Per-user isolated PDF uploads
└── tests/
    └── test_app.py            # Automated end-to-end pytest suite
```

---

## Core Modules Implemented

1. **Module 1 — Student Dashboard**: Local-time personalized welcome popup (`Good Morning / Afternoon / Evening / Night`) on new login, KPI stat cards, subject progress bars, recent learning activities, and quick navigation tiles.
2. **Module 2 — PDF Upload & Text Extraction**: PyMuPDF extraction with `.pdf` extension & magic-byte validation, file-size limits, corrupted & password-protected PDF detection, and direct lecture notes pasting.
3. **Module 3 — AI Notes Summarizer**: Generates heading/bullet summaries with highlighted concepts, regenerate, copy, `.md` download, and listen-aloud actions.
4. **Module 4 — 2-Mark Question Generator**: Converts notes, PDFs, or syllabus topics into B.Tech semester exam 2-mark Q&A organized subject-wise and unit-wise.
5. **Module 5 — Randomized MCQ Generator**: Shuffles both question order and 4-option answer order, scores quizzes server-side, displays explanations, and persists results in SQLite.
6. **Module 6 — Voice Reader & Smart Dictation**: Text-to-speech (`Play`, `Pause`, `Resume`, `Stop`, adjustable `0.5x–2.0x` rate) via Speech Synthesis API, plus Speech Recognition dictation with permission & compatibility handling.
7. **Module 7 — AI Answer Analyser**: Evaluates relevance, concept correctness, missing points, grammar/clarity, and explanation quality with indicative marks, disclaimer, and improved sample answer.
8. **Module 8 — Learning Performance Overview**: Real per-student SQLite analytics clearly separated from an optional `SAMPLE DATA` reference benchmark.
9. **Quick Revision Checklist**: Extracts unit-wise checklist topics from PDFs, pasted notes, or syllabus text and persists completed/pending progress in SQLite.

---

## Installation Instructions

1. **Create and activate a Python virtual environment** (Python 3.10+ recommended):
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
2. **Install dependencies**:
   ```powershell
   pip install -r requirements.txt
   ```
3. **Configure environment variables**:
   Copy `.env.example` to `.env` and set a strong `FLASK_SECRET_KEY`:
   ```powershell
   Copy-Item .env.example .env
   ```

---

## AI API Configuration Instructions

API keys are loaded strictly in Python from `.env` / environment variables and are **never exposed to frontend JavaScript**.

- **Option 1 — Google Gemini**:
  Set `AI_PROVIDER=gemini` (or `auto`) and `GEMINI_API_KEY=<your-key>` in `.env`.
- **Option 2 — OpenAI**:
  Set `AI_PROVIDER=openai` (or `auto`) and `OPENAI_API_KEY=<your-key>` in `.env`.
- **Option 3 — Custom OpenAI-Compatible Provider (e.g., Groq, OpenRouter)**:
  Set `AI_PROVIDER=custom`, `AI_API_KEY=<your-key>`, `AI_BASE_URL=https://api.groq.com/openai/v1`, and `AI_MODEL=llama-3.3-70b-versatile`.
- **Demo Mode (Zero-Key Default)**:
  If no API key is configured (or if a live AI request fails due to network/API errors), the app automatically runs in clearly labelled **`DEMO MODE`** so every module remains testable without claiming demo outputs are live AI.

---

## Running the Application

Initialize/run the application directly (SQLite tables initialize automatically on startup):

```powershell
.\.venv\Scripts\python.exe app.py
```

Open your browser at `http://127.0.0.1:5000`.

---

## Running Automated Tests

```powershell
.\.venv\Scripts\pytest.exe -v
```
