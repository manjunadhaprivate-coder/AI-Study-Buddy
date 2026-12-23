# AI Study Buddy & Exam Helper (PS-02 – AI & Education)

> **Study Smarter. Prepare Better. Achieve More.**

A full-stack educational SaaS web application built with **Flask**, **SQLite**, **PyMuPDF (`pymupdf-lite`)**, **HTML5/CSS3**, and **Vanilla JavaScript**. Ready for both **local execution** and **free Vercel Python serverless demonstration**.

---

## Project Structure

```text
AI_StudyBuddy/
├── api/
│   └── index.py               # Vercel Python serverless WSGI entry point
├── app.py                     # Flask application factory, pages, and protected REST APIs
├── vercel.json                # Vercel routing & framework configuration
├── .vercelignore              # Excludes local venv, tests, DB, and .env from Vercel bundle
├── requirements.txt           # Production runtime dependencies (lightweight for Vercel)
├── requirements-dev.txt       # Local testing dependencies (pytest)
├── .env                       # Local environment config (gitignored)
├── .env.example               # Example environment configuration
├── README.md                  # Documentation and deployment guide
├── database/
│   ├── __init__.py
│   ├── database.db            # Local SQLite database (auto-initialized; uses /tmp on Vercel)
│   └── db_init.py             # Schema (10 tables), demo seeding & serverless /tmp path logic
├── templates/
│   ├── base.html              # Base layout, theme init, CSRF meta, shared scripts
│   ├── index.html             # Landing page
│   ├── register.html          # Student registration page
│   ├── login.html             # Student login page (+ 1-click Demo Student option)
│   └── dashboard.html         # Protected 8-module student workspace & welcome modal
├── static/
│   ├── css/
│   │   └── style.css          # Purple / Indigo / Blue / White Light & Dark theme
│   └── js/
│       ├── script.js          # Shared Fetch API, CSRF, markdown, theme & greeting helpers
│       ├── auth.js            # Registration, login & demo login handlers
│       └── dashboard.js       # All 8 modules, Quick Revision Checklist & Voice APIs
├── services/
│   ├── __init__.py
│   ├── ai_service.py          # Secure env-based AI client + clearly labelled DEMO MODE
│   └── pdf_service.py         # PyMuPDF validation, size caps & in-memory/temp extraction
├── utils/
│   ├── __init__.py
│   └── auth.py                # Werkzeug hashing, validation, CSRF & serverless session guard
├── uploads/                   # Local user PDF uploads (uses /tmp on Vercel)
└── tests/
    └── test_app.py            # Automated end-to-end pytest suite
```

---

## Core Modules Implemented

1. **Module 1 — Student Dashboard**: Local-time personalized welcome popup (`Good Morning / Afternoon / Evening / Night`) on new login, KPI stat cards, subject progress bars, recent learning activities, and quick navigation tiles.
2. **Module 2 — PDF Upload & Text Extraction**: PyMuPDF (`pymupdf-lite`) extraction with `.pdf` extension & magic-byte validation, file-size limits (`10 MB` local / `4 MB` Vercel serverless payload safe cap), corrupted & password-protected PDF detection, drag-and-drop, and direct lecture notes pasting.
3. **Module 3 — AI Notes Summarizer**: Generates heading/bullet summaries with highlighted concepts, regenerate, copy, `.md` download, and listen-aloud actions.
4. **Module 4 — 2-Mark Question Generator**: Converts notes, PDFs, or syllabus topics into B.Tech semester exam 2-mark Q&A organized subject-wise and unit-wise.
5. **Module 5 — Randomized MCQ Generator**: Shuffles both question order and 4-option answer order, scores quizzes server-side, displays explanations, and persists results in SQLite.
6. **Module 6 — Voice Reader & Smart Dictation**: Text-to-speech (`Play`, `Pause`, `Resume`, `Stop`, adjustable `0.5x–2.0x` rate) via Speech Synthesis API, plus Speech Recognition dictation with permission & compatibility handling.
7. **Module 7 — AI Answer Analyser**: Evaluates relevance, concept correctness, missing points, grammar/clarity, and explanation quality with indicative marks, disclaimer, and improved sample answer.
8. **Module 8 — Learning Performance Overview**: Real per-student SQLite analytics clearly separated from an optional `SAMPLE DATA` reference benchmark.
9. **Quick Revision Checklist**: Extracts unit-wise checklist topics from PDFs, pasted notes, or syllabus text and persists completed/pending progress in SQLite.

---

## Local Installation & Testing

1. **Create and activate a Python virtual environment** (Python 3.10+):
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
2. **Install runtime + test dependencies**:
   ```powershell
   pip install -r requirements-dev.txt
   ```
3. **Run the application locally**:
   ```powershell
   .\.venv\Scripts\python.exe app.py
   ```
   Open `http://127.0.0.1:5000`. You can register a new student account or click **Try Demo Student Account** (`demo@aistudybuddy.edu` / `DemoPass123`) on the login page.
4. **Run automated tests**:
   ```powershell
   .\.venv\Scripts\pytest.exe -v
   ```

---

## Vercel Deployment (Free Demo Tier)

- **Entry Point**: `api/index.py` (imports Flask `app` from `app.py`)
- **Configuration**: `vercel.json` (`"framework": null` with `/(.*) -> /api/index` rewrite)
- **Temporary Storage**: On Vercel, the filesystem is read-only outside `/tmp`. The app automatically switches `DATABASE_PATH` to `/tmp/ai_study_buddy/database.db` and `UPLOAD_FOLDER` to `/tmp/ai_study_buddy/uploads`, re-initializes the database automatically if `/tmp` recycles, seeds the Demo Student account, and caps PDF upload size at `4 MB` to stay under Vercel's `4.5 MB` request body limit.
- **Required Environment Variables**: **None required** for free Demo Mode (a deterministic demo session key and `DEMO MODE` AI fallback activate automatically). Optionally set:
  - `FLASK_SECRET_KEY` (recommended long random secret)
  - `GEMINI_API_KEY` or `OPENAI_API_KEY` (optional for Live AI instead of Demo Mode)
