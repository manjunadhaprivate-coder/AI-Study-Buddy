# AI Study Buddy

> **Study Smarter. Prepare Better. Achieve More.**

A focused educational web application built with **Flask**, **SQLite**, **PyMuPDF (`pymupdf-lite`)**, **HTML5/CSS3**, and **Vanilla JavaScript** in a light green, yellow, and white glassmorphism design.

---

## Project Structure

```text
AI_StudyBuddy/
├── api/
│   └── index.py               # Serverless WSGI entry point
├── app.py                     # Flask application factory, pages, and protected REST APIs
├── vercel.json                # Vercel routing & framework configuration
├── .vercelignore              # Excludes local venv, tests, DB, and .env from Vercel bundle
├── requirements.txt           # Production runtime dependencies
├── requirements-dev.txt       # Local testing dependencies (pytest)
├── .env                       # Local environment config (gitignored)
├── .env.example               # Example environment configuration
├── README.md                  # Project documentation
├── database/
│   ├── __init__.py
│   ├── database.db            # Local SQLite database (migrated safely without reset)
│   └── db_init.py             # Schema, safe additive migrations & progress sync
├── templates/
│   ├── base.html              # Base layout, CSRF meta, shared scripts
│   ├── index.html             # Landing page
│   ├── register.html          # Student registration page
│   ├── login.html             # Student login page
│   └── dashboard.html         # Protected 5-module student workspace & Settings
├── static/
│   ├── css/
│   │   └── style.css          # Green, Yellow & White Glassmorphism design system
│   └── js/
│       ├── script.js          # Shared Fetch API, CSRF, markdown & greeting helpers
│       ├── auth.js            # Registration & login validation handlers
│       └── dashboard.js       # 5 core modules + Settings & Profile interactivity
├── services/
│   ├── __init__.py
│   ├── ai_service.py          # Secure env-based AI client + grounded local study engine
│   └── pdf_service.py         # PyMuPDF validation, OCR detection & text extraction
├── utils/
│   ├── __init__.py
│   └── auth.py                # Werkzeug hashing, validation, CSRF & session guards
├── uploads/                   # User-isolated PDF uploads
└── tests/
    └── test_app.py            # Automated end-to-end pytest suite
```

---

## Core Modules

1. **Student Dashboard**: Time-aware personal greeting, four live database metric cards (`Total PDFs`, `Total Summaries`, `Total 2-Mark Questions`, `Total MCQ Tests`), circular study progress indicator, quick access shortcuts, recent activities, and motivational card.
2. **PDF Upload & AI Notes Summarizer**: Validated PDF uploads via PyMuPDF with OCR detection for image-only PDFs, manual lecture note pasting, organized summaries (headings, concepts, definitions, formulas, examples), plus Regenerate, Copy, Download, and Clear controls.
3. **2-Mark Question Generator**: Concise, exam-oriented short questions and 2–4 sentence answers organized by subject and unit, with Regenerate, Copy All, Download, and Clear controls.
4. **Randomized MCQ Generator**: Shuffled question order and 4-option order, step-by-step quiz navigation (`Previous`, `Next`, question counter, progress bar), duplicate-submission prevention, and detailed result breakdown (`Total`, `Correct`, `Incorrect`, `Unanswered`, `Score`, `Percentage`, review, and explanations).
5. **Learning Performance Overview**: Actual student database analytics (`Completed MCQ Tests`, `Average Score`, `Highest Score`, score chart, subject-wise breakdown, and activity history) with clean empty states.
6. **Profile & Settings**: Update display name, preferred subject, study goal, and account password.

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
   Open `http://127.0.0.1:5000` in your browser.
4. **Run automated tests**:
   ```powershell
   .\.venv\Scripts\pytest.exe -v
   ```

---

## AI API Configuration

API keys are read strictly on the Python backend from `.env` or environment variables and are never exposed in frontend code:

- **Google Gemini**: Set `AI_PROVIDER=gemini` (or `auto`) and `GEMINI_API_KEY=<your-key>`.
- **OpenAI**: Set `AI_PROVIDER=openai` (or `auto`) and `OPENAI_API_KEY=<your-key>`.
- **Custom OpenAI-Compatible Endpoint**: Set `AI_PROVIDER=custom`, `AI_API_KEY`, `AI_BASE_URL`, and `AI_MODEL`.
- If no external API key is configured, the backend uses its built-in extractive study engine grounded strictly in your supplied study material.
