import io
import os
import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pymupdf
import pytest

from app import create_app

ROOT_DIR = Path(__file__).resolve().parent.parent


def _make_pdf_bytes(text: str, password: str | None = None) -> bytes:
    """Create a real in-memory PDF via PyMuPDF for testing."""
    doc = pymupdf.open()
    page = doc.new_page()
    if text:
        page.insert_text((72, 72), text)
    if password:
        perm = pymupdf.PDF_PERM_ACCESSIBILITY
        encrypt_meth = pymupdf.PDF_ENCRYPT_AES_256
        data = doc.tobytes(encryption=encrypt_meth, user_pw=password, owner_pw=password, permissions=perm)
    else:
        data = doc.tobytes()
    doc.close()
    return data


def _extract_csrf(html: str) -> str:
    match = re.search(r'<meta name="csrf-token" content="([^"]+)"', html)
    assert match, "CSRF meta tag not found in HTML"
    return match.group(1)


def _register_and_login(client, full_name: str, email: str, password: str = "StudyPass123"):
    page = client.get("/register")
    csrf = _extract_csrf(page.get_data(as_text=True))
    reg_resp = client.post(
        "/api/auth/register",
        json={
            "full_name": full_name,
            "email": email,
            "password": password,
            "confirm_password": password,
        },
        headers={"X-CSRFToken": csrf},
    )
    assert reg_resp.status_code == 201

    login_page = client.get("/login")
    login_csrf = _extract_csrf(login_page.get_data(as_text=True))
    login_resp = client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
        headers={"X-CSRFToken": login_csrf},
    )
    assert login_resp.status_code == 200
    dash = client.get("/dashboard")
    assert dash.status_code == 200
    dash_html = dash.get_data(as_text=True)
    return _extract_csrf(dash_html), dash_html


@pytest.fixture()
def app_instance(tmp_path, monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "local")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("AI_API_KEY", raising=False)

    db_file = tmp_path / "test_study_buddy.db"
    upload_dir = tmp_path / "uploads"
    app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-secret-key-for-pytest",
            "DATABASE_PATH": str(db_file),
            "UPLOAD_FOLDER": str(upload_dir),
            "MAX_CONTENT_LENGTH": 2 * 1024 * 1024,
        }
    )
    return app


@pytest.fixture()
def client(app_instance):
    return app_instance.test_client()


def test_database_tables_and_migrations(app_instance):
    expected_tables = {
        "users",
        "uploaded_documents",
        "subjects",
        "study_notes",
        "generated_questions",
        "mcq_questions",
        "quiz_results",
        "learning_activities",
        "student_progress",
    }
    conn = sqlite3.connect(app_instance.config["DATABASE_PATH"])
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    user_cols = {r[1] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
    conn.close()

    actual = {r[0] for r in rows}
    assert expected_tables.issubset(actual)
    assert "study_goal" in user_cols
    assert "preferred_subject" in user_cols


def test_existing_database_records_preserved():
    """Verify the existing workspace database retains Mohan's account & records safely."""
    real_db = ROOT_DIR / "database" / "database.db"
    if not real_db.exists():
        pytest.skip("No existing database.db present")

    # Opening app in read/migrate check must never remove existing user rows
    conn = sqlite3.connect(str(real_db))
    row = conn.execute("SELECT id, full_name, email FROM users WHERE email = ?", ("manjunadha.private@gmail.com",)).fetchone()
    conn.close()
    assert row is not None
    assert row[1] == "Mohan"


def test_auth_registration_login_greeting_and_logout(app_instance, client):
    unauth_dash = client.get("/dashboard")
    assert unauth_dash.status_code == 302
    assert "/login" in unauth_dash.headers["Location"]
    assert client.get("/api/dashboard/overview").status_code == 401

    assert client.get("/").status_code == 200
    reg_html = client.get("/register").get_data(as_text=True)
    csrf = _extract_csrf(reg_html)

    # Weak password rejected
    assert (
        client.post(
            "/api/auth/register",
            json={
                "full_name": "Rahul Sharma",
                "email": "rahul@example.com",
                "password": "weak",
                "confirm_password": "weak",
            },
            headers={"X-CSRFToken": csrf},
        ).status_code
        == 400
    )

    # Valid registration succeeds
    assert (
        client.post(
            "/api/auth/register",
            json={
                "full_name": "Rahul Sharma",
                "email": "rahul@example.com",
                "password": "Password123",
                "confirm_password": "Password123",
            },
            headers={"X-CSRFToken": csrf},
        ).status_code
        == 201
    )

    # Verify password is hashed (not plain text)
    conn = sqlite3.connect(app_instance.config["DATABASE_PATH"])
    pw_hash = conn.execute("SELECT password_hash FROM users WHERE email = ?", ("rahul@example.com",)).fetchone()[0]
    conn.close()
    assert pw_hash != "Password123" and len(pw_hash) > 30

    # Duplicate email rejected
    assert (
        client.post(
            "/api/auth/register",
            json={
                "full_name": "Rahul Copy",
                "email": "RAHUL@example.com",
                "password": "Password123",
                "confirm_password": "Password123",
            },
            headers={"X-CSRFToken": csrf},
        ).status_code
        == 409
    )

    # Wrong password rejected
    login_csrf = _extract_csrf(client.get("/login").get_data(as_text=True))
    assert (
        client.post(
            "/api/auth/login",
            json={"email": "rahul@example.com", "password": "WrongPassword99"},
            headers={"X-CSRFToken": login_csrf},
        ).status_code
        == 401
    )

    # Valid login triggers welcome popup ONCE
    assert (
        client.post(
            "/api/auth/login",
            json={"email": "rahul@example.com", "password": "Password123"},
            headers={"X-CSRFToken": login_csrf},
        ).status_code
        == 200
    )

    first_dash = client.get("/dashboard").get_data(as_text=True)
    assert 'data-show-welcome="true"' in first_dash
    assert 'data-username="Rahul Sharma"' in first_dash

    second_dash = client.get("/dashboard").get_data(as_text=True)
    assert 'data-show-welcome="false"' in second_dash

    # Logout blocks access again
    dash_csrf = _extract_csrf(second_dash)
    assert client.post("/api/auth/logout", headers={"X-CSRFToken": dash_csrf}).status_code == 200
    assert client.get("/dashboard").status_code == 302


def test_csrf_protection_enforced(client):
    resp = client.post(
        "/api/auth/register",
        json={
            "full_name": "No CSRF",
            "email": "nocsrf@example.com",
            "password": "Password123",
            "confirm_password": "Password123",
        },
    )
    assert resp.status_code == 403


def test_pdf_upload_validation_ocr_detection_and_extraction(client):
    csrf, _ = _register_and_login(client, "Priya Nair", "priya@example.com")

    # 1. Non-PDF extension rejected
    assert (
        client.post(
            "/api/materials/upload-pdf",
            data={"subject_name": "Java", "file": (io.BytesIO(b"hello"), "notes.txt")},
            headers={"X-CSRFToken": csrf},
            content_type="multipart/form-data",
        ).status_code
        == 400
    )

    # 2. Fake/corrupted PDF rejected
    assert (
        client.post(
            "/api/materials/upload-pdf",
            data={"subject_name": "Java", "file": (io.BytesIO(b"%PDF-1.4 corrupted garbage"), "broken.pdf")},
            headers={"X-CSRFToken": csrf},
            content_type="multipart/form-data",
        ).status_code
        == 400
    )

    # 3. Password-protected PDF rejected cleanly
    locked_bytes = _make_pdf_bytes("Secret Java Notes", password="secret")
    locked_resp = client.post(
        "/api/materials/upload-pdf",
        data={"subject_name": "Java", "file": (io.BytesIO(locked_bytes), "locked.pdf")},
        headers={"X-CSRFToken": csrf},
        content_type="multipart/form-data",
    )
    assert locked_resp.status_code == 400
    assert "password" in locked_resp.get_json()["error"].lower()

    # 4. PDF with no extractable text detects OCR requirement
    empty_text_pdf = _make_pdf_bytes("")
    ocr_resp = client.post(
        "/api/materials/upload-pdf",
        data={"subject_name": "Java", "file": (io.BytesIO(empty_text_pdf), "scanned.pdf")},
        headers={"X-CSRFToken": csrf},
        content_type="multipart/form-data",
    )
    assert ocr_resp.status_code == 400
    assert "ocr" in ocr_resp.get_json()["error"].lower()

    # 5. Oversized PDF rejected (limit is 2 MB in test fixture)
    oversized_bytes = b"%PDF-1.4\n" + (b"0" * (2 * 1024 * 1024 + 512))
    assert (
        client.post(
            "/api/materials/upload-pdf",
            data={"subject_name": "Java", "file": (io.BytesIO(oversized_bytes), "huge.pdf")},
            headers={"X-CSRFToken": csrf},
            content_type="multipart/form-data",
        ).status_code
        == 413
    )

    # 6. Valid PDF extracted cleanly via PyMuPDF
    valid_bytes = _make_pdf_bytes(
        "Object Oriented Programming in Java.\n"
        "Classes and Objects define blueprints and instances.\n"
        "Inheritance allows a subclass to reuse fields and methods from a superclass.\n"
        "Polymorphism enables method overloading and method overriding."
    )
    ok_resp = client.post(
        "/api/materials/upload-pdf",
        data={"subject_name": "Java Programming", "file": (io.BytesIO(valid_bytes), "java_unit1.pdf")},
        headers={"X-CSRFToken": csrf},
        content_type="multipart/form-data",
    )
    assert ok_resp.status_code == 201
    mat = ok_resp.get_json()["material"]
    assert mat["page_count"] == 1
    assert "Inheritance" in mat["extracted_text"]


def test_five_core_modules_and_settings_workflow(client):
    csrf, _ = _register_and_login(client, "Arjun Kumar", "arjun@example.com")

    # Fresh account starts with real empty zero metrics (no fabricated numbers)
    init_perf = client.get("/api/performance").get_json()
    assert init_perf["summary"]["completed_tests"] == 0
    assert init_perf["summary"]["average_score"] == 0.0
    assert init_perf["subject_progress"] == []
    assert "sample_reference" not in init_perf

    sample_notes = (
        "Unit 1: Introduction to Java, Classes and Objects, Constructors, Data Types.\n"
        "Encapsulation is defined as wrapping data and methods together inside a class using access modifiers.\n"
        "Inheritance allows a child class to acquire properties and behaviors from a parent class, for example using extends.\n"
        "Polymorphism allows one method interface to exhibit different behaviors via overloading and overriding.\n"
        "Bytecode is platform-independent intermediate code executed by the Java Virtual Machine.\n"
        "Abstraction hides internal implementation details while exposing essential behavior through interfaces."
    )

    # Upload PDF
    pdf_resp = client.post(
        "/api/materials/upload-pdf",
        data={"subject_name": "Java Programming", "file": (io.BytesIO(_make_pdf_bytes(sample_notes)), "java_notes.pdf")},
        headers={"X-CSRFToken": csrf},
        content_type="multipart/form-data",
    )
    assert pdf_resp.status_code == 201
    doc_id = pdf_resp.get_json()["material"]["id"]

    # Module 2: Summarizer + insufficient source rejection
    too_short = client.post(
        "/api/notes/summarize",
        json={"subject_name": "Java", "source_text": "Too short note."},
        headers={"X-CSRFToken": csrf},
    )
    assert too_short.status_code == 400

    sum_resp = client.post(
        "/api/notes/summarize",
        json={"document_id": doc_id, "subject_name": "Java Programming", "title": "Java OOP Summary"},
        headers={"X-CSRFToken": csrf},
    )
    assert sum_resp.status_code == 201
    note = sum_resp.get_json()["note"]
    assert "##" in note["summary_markdown"]
    assert "Encapsulation" in note["summary_markdown"] or "Inheritance" in note["summary_markdown"]

    # Module 3: 2-Mark Questions
    two_mark_resp = client.post(
        "/api/two-mark/generate",
        json={"document_id": doc_id, "subject_name": "Java Programming", "unit_name": "Unit 1", "count": 4},
        headers={"X-CSRFToken": csrf},
    )
    assert two_mark_resp.status_code == 201
    qs = two_mark_resp.get_json()["questions"]
    assert len(qs) >= 2
    assert all(q["marks"] == 2 for q in qs)
    # Verify no duplicate questions
    q_texts = [q["question_text"].lower() for q in qs]
    assert len(q_texts) == len(set(q_texts))

    # Module 4: Randomized MCQs + partial/unanswered submission + duplicate protection
    mcq_gen_resp = client.post(
        "/api/mcq/generate",
        json={"document_id": doc_id, "subject_name": "Java Programming", "count": 4},
        headers={"X-CSRFToken": csrf},
    )
    assert mcq_gen_resp.status_code == 201
    mcq_data = mcq_gen_resp.get_json()
    quiz_session_id = mcq_data["quiz_session_id"]
    questions = mcq_data["questions"]
    assert len(questions) >= 3
    assert all("correct_answer" not in q and len(q["options"]) == 4 for q in questions)
    assert all(len(set(o.lower() for o in q["options"])) == 4 for q in questions)

    # Leave the last question unanswered to verify unanswered/incorrect/correct counts
    partial_answers = {str(q["id"]): q["options"][0] for q in questions[:-1]}
    submit_resp = client.post(
        "/api/mcq/submit",
        json={"quiz_session_id": quiz_session_id, "answers": partial_answers},
        headers={"X-CSRFToken": csrf},
    )
    assert submit_resp.status_code == 200
    result = submit_resp.get_json()["result"]
    assert result["total_questions"] == len(questions)
    assert result["unanswered_count"] == 1
    assert result["correct_count"] + result["incorrect_count"] + result["unanswered_count"] == result["total_questions"]

    # Duplicate submission blocked with 409
    dup_submit = client.post(
        "/api/mcq/submit",
        json={"quiz_session_id": quiz_session_id, "answers": partial_answers},
        headers={"X-CSRFToken": csrf},
    )
    assert dup_submit.status_code == 409

    # Detailed result endpoint returns review
    detail_resp = client.get(f"/api/mcq/results/{result['id']}")
    assert detail_resp.status_code == 200
    assert len(detail_resp.get_json()["result"]["review"]) == len(questions)

    # Module 1 & 5: Dashboard Overview & Learning Performance reflect real records
    dash_ov = client.get("/api/dashboard/overview").get_json()
    assert dash_ov["stats"]["total_pdfs"] == 1
    assert dash_ov["stats"]["total_summaries"] == 1
    assert dash_ov["stats"]["total_two_mark_questions"] == len(qs)
    assert dash_ov["stats"]["total_mcq_tests"] == 1
    assert dash_ov["stats"]["progress_percent"] > 0

    perf = client.get("/api/performance").get_json()
    assert perf["summary"]["completed_tests"] == 1
    assert perf["summary"]["total_pdfs"] == 1
    assert len(perf["subject_progress"]) == 1
    assert perf["subject_progress"][0]["subject_name"] == "Java Programming"

    # Settings: Profile update & Password change
    prof_resp = client.patch(
        "/api/profile",
        json={"full_name": "Arjun K.", "preferred_subject": "Java Programming", "study_goal": "Revise 2 chapters daily"},
        headers={"X-CSRFToken": csrf},
    )
    assert prof_resp.status_code == 200
    assert prof_resp.get_json()["profile"]["full_name"] == "Arjun K."

    pw_resp = client.post(
        "/api/profile/password",
        json={
            "current_password": "StudyPass123",
            "new_password": "NewStudyPass456",
            "confirm_new_password": "NewStudyPass456",
        },
        headers={"X-CSRFToken": csrf},
    )
    assert pw_resp.status_code == 200

    # Logout & login with new password works
    assert client.post("/api/auth/logout", headers={"X-CSRFToken": csrf}).status_code == 200
    login_csrf = _extract_csrf(client.get("/login").get_data(as_text=True))
    assert (
        client.post(
            "/api/auth/login",
            json={"email": "arjun@example.com", "password": "NewStudyPass456"},
            headers={"X-CSRFToken": login_csrf},
        ).status_code
        == 200
    )


def test_user_data_isolation_between_accounts(app_instance):
    client_a = app_instance.test_client()
    client_b = app_instance.test_client()

    csrf_a, _ = _register_and_login(client_a, "Student A", "studenta@example.com")
    csrf_b, _ = _register_and_login(client_b, "Student B", "studentb@example.com")

    mat_resp = client_a.post(
        "/api/materials/paste-notes",
        json={
            "subject_name": "Secret Subject A",
            "title": "Student A Private Doc",
            "content": "Confidential study content belonging exclusively to Student A for exam preparation.",
        },
        headers={"X-CSRFToken": csrf_a},
    )
    assert mat_resp.status_code == 201
    doc_a_id = mat_resp.get_json()["material"]["id"]

    # Student B must see zero records from Student A
    assert client_b.get("/api/materials").get_json()["materials"] == []
    assert client_b.get("/api/notes").get_json()["notes"] == []
    assert client_b.get("/api/two-mark").get_json()["questions"] == []
    assert client_b.get("/api/performance").get_json()["summary"]["completed_tests"] == 0

    # Student B must NOT read, summarize, or delete Student A's IDs
    assert client_b.get(f"/api/materials/{doc_a_id}").status_code == 404
    assert client_b.delete(f"/api/materials/{doc_a_id}", headers={"X-CSRFToken": csrf_b}).status_code == 404
    assert (
        client_b.post(
            "/api/notes/summarize",
            json={"document_id": doc_a_id, "subject_name": "Hack"},
            headers={"X-CSRFToken": csrf_b},
        ).status_code
        == 404
    )


def test_ai_provider_live_and_fallback_never_exposes_key(tmp_path, monkeypatch):
    import requests as req_lib

    secret_dummy_key = "AIzaSySecretUnitTestKey987654321"
    monkeypatch.setenv("AI_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", secret_dummy_key)

    app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-secret-key-for-ai",
            "DATABASE_PATH": str(tmp_path / "ai_test.db"),
            "UPLOAD_FOLDER": str(tmp_path / "uploads"),
        }
    )
    client = app.test_client()
    csrf, dash_html = _register_and_login(client, "Kiran Rao", "kiran@example.com")

    # API key must NEVER appear in HTML, session API, or static JS
    assert secret_dummy_key not in dash_html
    assert secret_dummy_key not in client.get("/api/auth/session").get_data(as_text=True)
    for static_path in ("/static/css/style.css", "/static/js/script.js", "/static/js/auth.js", "/static/js/dashboard.js"):
        resp = client.get(static_path)
        assert resp.status_code == 200
        assert secret_dummy_key not in resp.get_data(as_text=True)

    # 1. Mock Live AI Gemini response
    class FakeResp:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": '{"title": "Binary Trees Summary", "summary_markdown": "## Overview\\n- Binary trees store hierarchical nodes with at most two children.", "key_concepts": ["Root", "Leaf"]}'
                                }
                            ]
                        }
                    }
                ]
            }

    monkeypatch.setattr(req_lib, "post", lambda *args, **kwargs: FakeResp())
    live_resp = client.post(
        "/api/notes/summarize",
        json={
            "subject_name": "Data Structures",
            "source_text": "Binary trees are hierarchical data structures where each parent node has left and right child pointers.",
        },
        headers={"X-CSRFToken": csrf},
    )
    assert live_resp.status_code == 201
    assert live_resp.get_json()["note"]["generation_mode"] == "ai"

    # 2. Mock network failure -> graceful fallback to local content analysis
    def raise_conn_error(*args, **kwargs):
        raise req_lib.ConnectionError("Simulated offline failure")

    monkeypatch.setattr(req_lib, "post", raise_conn_error)
    fb_resp = client.post(
        "/api/notes/summarize",
        json={
            "subject_name": "Data Structures",
            "source_text": "Binary search trees keep left child values smaller than the parent node and right child values larger than the parent.",
        },
        headers={"X-CSRFToken": csrf},
    )
    assert fb_resp.status_code == 201
    fb_json = fb_resp.get_json()
    assert fb_json["note"]["generation_mode"] == "local"
    assert "local content analysis" in (fb_json["notice"] or "").lower()


def test_branding_cleanup_removed_modules_and_palette(client):
    csrf, dash_html = _register_and_login(client, "Design Auditor", "design@example.com")

    # Removed module routes must return 404
    assert client.get("/api/checklist").status_code == 404
    assert client.post("/api/answer-analyser/evaluate", json={}, headers={"X-CSRFToken": csrf}).status_code == 404

    pages_to_check = [
        client.get("/").get_data(as_text=True),
        client.get("/register").get_data(as_text=True),
        client.get("/login").get_data(as_text=True),
        dash_html,
    ]
    forbidden_terms = [
        "PS-02",
        "Exam Helper",
        "Problem Statement",
        "DEMO MODE",
        "Free Demo Access",
        "SAMPLE DATA",
        "Answer Analyser",
        "Revision Checklist",
        "Voice Reader",
        "Smart Dictation",
    ]
    for html in pages_to_check:
        for term in forbidden_terms:
            assert term.lower() not in html.lower(), f"Forbidden text '{term}' still present in rendered HTML"

    # Strict Green/Yellow/White CSS palette verification (no purple/blue/burgundy/maroon/dark theme)
    css = client.get("/static/css/style.css").get_data(as_text=True)
    assert "#477A58" in css
    assert "#E8C547" in css
    assert "#E6E8EA" in css
    assert "#343A40" in css
    assert "#AEB4B8" in css
    assert "backdrop-filter: blur" in css
    assert "scale(1.03)" in css
    assert "translateY(-4px)" in css

    for banned_css in ("7c3aed", "4f46e5", "2563eb", "3b82f6", "800020", "data-theme=\"dark\"", "maroon", "burgundy", "purple"):
        assert banned_css.lower() not in css.lower(), f"Disallowed CSS token '{banned_css}' found in style.css"


def test_vercel_entrypoint_and_serverless_temp_storage(tmp_path, monkeypatch):
    import importlib
    import tempfile

    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.delenv("FLASK_SECRET_KEY", raising=False)
    monkeypatch.delenv("DATABASE_PATH", raising=False)
    monkeypatch.delenv("UPLOAD_FOLDER", raising=False)
    monkeypatch.delenv("SESSION_COOKIE_SECURE", raising=False)
    monkeypatch.delenv("MAX_UPLOAD_MB", raising=False)
    monkeypatch.setenv("AI_PROVIDER", "local")

    import app as app_module
    import api.index as vercel_entry

    importlib.reload(app_module)
    importlib.reload(vercel_entry)
    v_app = vercel_entry.app

    temp_root = str(tmp_path / "ai_study_buddy")
    assert v_app.config["DATABASE_PATH"].startswith(temp_root)
    assert v_app.config["UPLOAD_FOLDER"].startswith(temp_root)
    assert v_app.config["MAX_CONTENT_LENGTH"] == 4 * 1024 * 1024
    assert v_app.config["SESSION_COOKIE_SECURE"] is True

    v_app.config["SESSION_COOKIE_SECURE"] = False
    v_client = v_app.test_client()

    health = v_client.get("/api/health")
    assert health.status_code == 200

    # Registration + Login continuity across /tmp wipe
    reg_csrf = _extract_csrf(v_client.get("/register").get_data(as_text=True))
    assert (
        v_client.post(
            "/api/auth/register",
            json={
                "full_name": "Vercel Student",
                "email": "vercel_student@example.com",
                "password": "Password123",
                "confirm_password": "Password123",
            },
            headers={"X-CSRFToken": reg_csrf},
        ).status_code
        == 201
    )

    db_file = Path(v_app.config["DATABASE_PATH"])
    if db_file.exists():
        db_file.unlink()

    login_csrf = _extract_csrf(v_client.get("/login").get_data(as_text=True))
    assert (
        v_client.post(
            "/api/auth/login",
            json={"email": "vercel_student@example.com", "password": "Password123"},
            headers={"X-CSRFToken": login_csrf},
        ).status_code
        == 200
    )
    assert v_client.get("/dashboard").status_code == 200


def test_malformed_json_handled_cleanly(client):
    csrf, _ = _register_and_login(client, "Edge Tester", "edge@example.com")
    assert (
        client.post(
            "/api/notes/summarize",
            data='["not", "an", "object"]',
            content_type="application/json",
            headers={"X-CSRFToken": csrf},
        ).status_code
        == 400
    )
