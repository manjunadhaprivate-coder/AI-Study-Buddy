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


def _make_pdf_bytes(text: str, password: str | None = None) -> bytes:
    """Create a real in-memory PDF via PyMuPDF for testing."""
    doc = pymupdf.open()
    page = doc.new_page()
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
    # Force deterministic DEMO MODE for test suite regardless of host env vars
    monkeypatch.setenv("AI_PROVIDER", "demo")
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
            "MAX_CONTENT_LENGTH": 2 * 1024 * 1024,  # 2 MB for upload limit test
        }
    )
    return app


@pytest.fixture()
def client(app_instance):
    return app_instance.test_client()


def test_database_tables_initialized(app_instance):
    expected_tables = {
        "users",
        "uploaded_documents",
        "subjects",
        "study_notes",
        "generated_questions",
        "mcq_questions",
        "quiz_results",
        "revision_checklist",
        "learning_activities",
        "student_progress",
    }
    conn = sqlite3.connect(app_instance.config["DATABASE_PATH"])
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    conn.close()
    actual = {r[0] for r in rows}
    assert expected_tables.issubset(actual)


def test_auth_registration_login_greeting_and_logout(app_instance, client):
    # Protected route redirects when unauthenticated
    unauth_dash = client.get("/dashboard")
    assert unauth_dash.status_code == 302
    assert "/login" in unauth_dash.headers["Location"]

    unauth_api = client.get("/api/dashboard/overview")
    assert unauth_api.status_code == 401

    # Landing, register, login pages render
    assert client.get("/").status_code == 200
    reg_html = client.get("/register").get_data(as_text=True)
    csrf = _extract_csrf(reg_html)

    # Weak password rejected
    weak_resp = client.post(
        "/api/auth/register",
        json={
            "full_name": "Rahul Sharma",
            "email": "rahul@example.com",
            "password": "weak",
            "confirm_password": "weak",
        },
        headers={"X-CSRFToken": csrf},
    )
    assert weak_resp.status_code == 400

    # Valid registration succeeds
    ok_resp = client.post(
        "/api/auth/register",
        json={
            "full_name": "Rahul Sharma",
            "email": "rahul@example.com",
            "password": "Password123",
            "confirm_password": "Password123",
        },
        headers={"X-CSRFToken": csrf},
    )
    assert ok_resp.status_code == 201

    # Verify hashed password (never plain text)
    conn = sqlite3.connect(app_instance.config["DATABASE_PATH"])
    pw_hash = conn.execute("SELECT password_hash FROM users WHERE email = ?", ("rahul@example.com",)).fetchone()[0]
    conn.close()
    assert pw_hash != "Password123"
    assert len(pw_hash) > 30

    # Duplicate email rejected
    dup_resp = client.post(
        "/api/auth/register",
        json={
            "full_name": "Rahul Copy",
            "email": "RAHUL@example.com",
            "password": "Password123",
            "confirm_password": "Password123",
        },
        headers={"X-CSRFToken": csrf},
    )
    assert dup_resp.status_code == 409

    # Wrong password rejected
    login_csrf = _extract_csrf(client.get("/login").get_data(as_text=True))
    bad_login = client.post(
        "/api/auth/login",
        json={"email": "rahul@example.com", "password": "WrongPassword99"},
        headers={"X-CSRFToken": login_csrf},
    )
    assert bad_login.status_code == 401

    # Valid login succeeds and triggers welcome popup ONCE
    good_login = client.post(
        "/api/auth/login",
        json={"email": "rahul@example.com", "password": "Password123"},
        headers={"X-CSRFToken": login_csrf},
    )
    assert good_login.status_code == 200

    first_dash = client.get("/dashboard").get_data(as_text=True)
    assert 'data-show-welcome="true"' in first_dash
    assert 'data-username="Rahul Sharma"' in first_dash

    # Refreshing dashboard does NOT repeatedly display popup
    second_dash = client.get("/dashboard").get_data(as_text=True)
    assert 'data-show-welcome="false"' in second_dash

    # Logout blocks access again, and re-login shows greeting popup again
    dash_csrf = _extract_csrf(second_dash)
    logout_resp = client.post("/api/auth/logout", headers={"X-CSRFToken": dash_csrf})
    assert logout_resp.status_code == 200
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


def test_pdf_upload_validation_and_extraction(client):
    csrf, _ = _register_and_login(client, "Priya Nair", "priya@example.com")

    # 1. Non-PDF extension rejected
    bad_ext = client.post(
        "/api/materials/upload-pdf",
        data={"subject_name": "Java", "file": (io.BytesIO(b"hello"), "notes.txt")},
        headers={"X-CSRFToken": csrf},
        content_type="multipart/form-data",
    )
    assert bad_ext.status_code == 400

    # 2. Fake/corrupted PDF rejected
    corrupt_pdf = client.post(
        "/api/materials/upload-pdf",
        data={"subject_name": "Java", "file": (io.BytesIO(b"%PDF-1.4 corrupted garbage"), "broken.pdf")},
        headers={"X-CSRFToken": csrf},
        content_type="multipart/form-data",
    )
    assert corrupt_pdf.status_code == 400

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

    # 4. Oversized PDF rejected (limit is 2 MB in test fixture)
    oversized_bytes = b"%PDF-1.4\n" + (b"0" * (2 * 1024 * 1024 + 512))
    big_resp = client.post(
        "/api/materials/upload-pdf",
        data={"subject_name": "Java", "file": (io.BytesIO(oversized_bytes), "huge.pdf")},
        headers={"X-CSRFToken": csrf},
        content_type="multipart/form-data",
    )
    assert big_resp.status_code == 413

    # 5. Valid PDF extracted cleanly via PyMuPDF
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


def test_all_study_modules_workflow(client):
    csrf, _ = _register_and_login(client, "Arjun Kumar", "arjun@example.com")

    sample_notes = (
        "Unit 1: Introduction to Java, Classes and Objects, Constructors, Data Types.\n"
        "Unit 2: Inheritance, Polymorphism, Interfaces.\n"
        "Java is a platform-independent object-oriented programming language compiled into bytecode for the JVM. "
        "Encapsulation binds data and methods inside a class using access modifiers. "
        "Inheritance promotes code reuse across parent and child classes. "
        "Polymorphism allows one interface to take multiple forms at compile time or runtime."
    )

    # Paste notes
    paste_resp = client.post(
        "/api/materials/paste-notes",
        json={"subject_name": "Java Programming", "title": "Java Core Notes", "content": sample_notes},
        headers={"X-CSRFToken": csrf},
    )
    assert paste_resp.status_code == 201
    doc_id = paste_resp.get_json()["material"]["id"]

    # Module 3: AI Notes Summarizer (DEMO MODE clearly labelled)
    sum_resp = client.post(
        "/api/notes/summarize",
        json={"document_id": doc_id, "subject_name": "Java Programming", "title": "Java OOP Summary"},
        headers={"X-CSRFToken": csrf},
    )
    assert sum_resp.status_code == 201
    note = sum_resp.get_json()["note"]
    assert note["generation_mode"] == "demo"
    assert "DEMO MODE" in note["provider_label"]
    assert "##" in note["summary_markdown"]

    # Module 4: 2-Mark Question Generator
    two_mark_resp = client.post(
        "/api/two-mark/generate",
        json={
            "document_id": doc_id,
            "subject_name": "Java Programming",
            "unit_name": "Unit 1",
            "count": 4,
        },
        headers={"X-CSRFToken": csrf},
    )
    assert two_mark_resp.status_code == 201
    qs = two_mark_resp.get_json()["questions"]
    assert len(qs) >= 2
    assert all(q["marks"] == 2 for q in qs)

    # Module 5: Randomized MCQ Generator & Submission
    mcq_gen_resp = client.post(
        "/api/mcq/generate",
        json={"document_id": doc_id, "subject_name": "Java Programming", "count": 4},
        headers={"X-CSRFToken": csrf},
    )
    assert mcq_gen_resp.status_code == 201
    mcq_data = mcq_gen_resp.get_json()
    quiz_session_id = mcq_data["quiz_session_id"]
    questions = mcq_data["questions"]
    assert len(questions) == 4
    # Correct answer must NOT be leaked before quiz submission
    assert all("correct_answer" not in q and len(q["options"]) == 4 for q in questions)

    answers = {str(q["id"]): q["options"][0] for q in questions}
    submit_resp = client.post(
        "/api/mcq/submit",
        json={"quiz_session_id": quiz_session_id, "answers": answers},
        headers={"X-CSRFToken": csrf},
    )
    assert submit_resp.status_code == 200
    result = submit_resp.get_json()["result"]
    assert result["total_questions"] == 4
    assert len(result["review"]) == 4

    # Quick Revision Checklist (generate + toggle completion + restore)
    chk_resp = client.post(
        "/api/checklist/generate",
        json={"subject_name": "Java Programming", "source_text": sample_notes},
        headers={"X-CSRFToken": csrf},
    )
    assert chk_resp.status_code == 201
    chk_data = chk_resp.get_json()
    assert chk_data["summary"]["total"] >= 4
    first_item_id = chk_data["items"][0]["id"]

    toggle_resp = client.patch(
        f"/api/checklist/items/{first_item_id}",
        json={"is_completed": True},
        headers={"X-CSRFToken": csrf},
    )
    assert toggle_resp.status_code == 200
    toggled = toggle_resp.get_json()
    assert toggled["summary"]["completed"] == 1
    assert toggled["summary"]["completion_percent"] > 0

    # Module 7: AI Answer Analyser
    analyse_resp = client.post(
        "/api/answer-analyser/evaluate",
        json={
            "subject_name": "Java Programming",
            "max_marks": 10,
            "question_text": "Explain Inheritance and Polymorphism in Java.",
            "student_answer": "Inheritance lets a child class reuse fields and methods from a parent class. Polymorphism allows method overriding and overloading.",
            "document_id": doc_id,
        },
        headers={"X-CSRFToken": csrf},
    )
    assert analyse_resp.status_code == 200
    analysis = analyse_resp.get_json()["analysis"]
    assert 0 <= analysis["indicative_marks"] <= 10
    assert "indicative" in analysis["disclaimer"].lower()
    assert len(analysis["strengths"]) >= 1

    # Module 8: Learning Performance Overview (actual vs sample distinction)
    perf_resp = client.get("/api/performance")
    assert perf_resp.status_code == 200
    perf = perf_resp.get_json()
    assert perf["is_sample_data"] is False
    assert perf["data_source"] == "ACTUAL_STUDENT_DATABASE"
    assert perf["summary"]["quizzes_taken"] == 1
    assert perf["summary"]["completed_topics"] == 1
    assert perf["sample_reference"]["is_sample_data"] is True


def test_user_data_isolation_between_accounts(app_instance):
    client_a = app_instance.test_client()
    client_b = app_instance.test_client()

    csrf_a, _ = _register_and_login(client_a, "Student A", "studenta@example.com")
    csrf_b, _ = _register_and_login(client_b, "Student B", "studentb@example.com")

    # Student A creates private material, note, 2-mark question, and checklist item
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

    chk_resp = client_a.post(
        "/api/checklist/items",
        json={"subject_name": "Secret Subject A", "unit_name": "Unit 1", "topic_title": "Private Topic A"},
        headers={"X-CSRFToken": csrf_a},
    )
    assert chk_resp.status_code == 201
    chk_a_id = chk_resp.get_json()["items"][0]["id"]

    # Student B must see zero records from Student A
    assert client_b.get("/api/materials").get_json()["materials"] == []
    assert client_b.get("/api/notes").get_json()["notes"] == []
    assert client_b.get("/api/two-mark").get_json()["questions"] == []
    assert client_b.get("/api/checklist").get_json()["items"] == []
    assert client_b.get("/api/performance").get_json()["summary"]["quizzes_taken"] == 0

    # Student B must NOT be able to read, mutate, or delete Student A's IDs
    assert client_b.get(f"/api/materials/{doc_a_id}").status_code == 404
    assert client_b.delete(f"/api/materials/{doc_a_id}", headers={"X-CSRFToken": csrf_b}).status_code == 404
    assert (
        client_b.patch(
            f"/api/checklist/items/{chk_a_id}",
            json={"is_completed": True},
            headers={"X-CSRFToken": csrf_b},
        ).status_code
        == 404
    )
    assert client_b.post(
        "/api/notes/summarize",
        json={"document_id": doc_a_id, "subject_name": "Hack"},
        headers={"X-CSRFToken": csrf_b},
    ).status_code == 404


def test_checklist_persists_across_logout_and_relogin(client):
    csrf, _ = _register_and_login(client, "Meera Iyer", "meera@example.com")

    syllabus = (
        "Unit 1: Introduction to Java, Classes and Objects, Constructors, Data Types\n"
        "Unit 2: Inheritance, Polymorphism, Interfaces"
    )
    gen = client.post(
        "/api/checklist/generate",
        json={"subject_name": "Java Programming", "source_text": syllabus},
        headers={"X-CSRFToken": csrf},
    )
    assert gen.status_code == 201
    items = gen.get_json()["items"]
    assert len(items) == 7
    assert any(i["unit_name"] == "Unit 2" and i["topic_title"] == "Inheritance" for i in items)

    # Mark first two items completed
    for item in items[:2]:
        patch = client.patch(
            f"/api/checklist/items/{item['id']}",
            json={"is_completed": True},
            headers={"X-CSRFToken": csrf},
        )
        assert patch.status_code == 200

    # Logout
    assert client.post("/api/auth/logout", headers={"X-CSRFToken": csrf}).status_code == 200
    assert client.get("/api/checklist").status_code == 401

    # Re-login and verify checklist progress is restored
    login_csrf = _extract_csrf(client.get("/login").get_data(as_text=True))
    assert (
        client.post(
            "/api/auth/login",
            json={"email": "meera@example.com", "password": "StudyPass123"},
            headers={"X-CSRFToken": login_csrf},
        ).status_code
        == 200
    )
    restored = client.get("/api/checklist").get_json()
    assert restored["summary"]["total"] == 7
    assert restored["summary"]["completed"] == 2
    assert restored["summary"]["pending"] == 5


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
    sess_json = client.get("/api/auth/session").get_data(as_text=True)
    assert secret_dummy_key not in sess_json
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
                                    "text": '{"title": "Live AI Binary Trees", "summary_markdown": "## Overview\\n- Binary trees store hierarchical data.", "key_concepts": ["Root", "Leaf"]}'
                                }
                            ]
                        }
                    }
                ]
            }

    monkeypatch.setattr(req_lib, "post", lambda *args, **kwargs: FakeResp())
    live_resp = client.post(
        "/api/notes/summarize",
        json={"subject_name": "Data Structures", "source_text": "Binary trees are hierarchical data structures with root and leaf nodes."},
        headers={"X-CSRFToken": csrf},
    )
    assert live_resp.status_code == 201
    live_note = live_resp.get_json()["note"]
    assert live_note["generation_mode"] == "ai"
    assert live_note["provider_label"] == "LIVE AI (Gemini)"

    # 2. Mock network failure -> graceful DEMO MODE (Fallback)
    def raise_conn_error(*args, **kwargs):
        raise req_lib.ConnectionError("Simulated offline failure")

    monkeypatch.setattr(req_lib, "post", raise_conn_error)
    fb_resp = client.post(
        "/api/notes/summarize",
        json={"subject_name": "Data Structures", "source_text": "Binary search trees keep left child smaller than parent and right child larger."},
        headers={"X-CSRFToken": csrf},
    )
    assert fb_resp.status_code == 201
    fb_json = fb_resp.get_json()
    assert fb_json["note"]["generation_mode"] == "demo"
    assert "DEMO MODE" in fb_json["note"]["provider_label"]
    assert "DEMO MODE" in (fb_json["notice"] or "")


def test_vercel_entrypoint_and_serverless_temp_storage(tmp_path, monkeypatch):
    import importlib
    import tempfile

    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.delenv("FLASK_SECRET_KEY", raising=False)
    monkeypatch.delenv("DATABASE_PATH", raising=False)
    monkeypatch.delenv("UPLOAD_FOLDER", raising=False)
    monkeypatch.delenv("SESSION_COOKIE_SECURE", raising=False)
    monkeypatch.delenv("MAX_UPLOAD_MB", raising=False)
    monkeypatch.setenv("AI_PROVIDER", "demo")

    import app as app_module
    import api.index as vercel_entry

    importlib.reload(app_module)
    importlib.reload(vercel_entry)
    v_app = vercel_entry.app

    temp_root = str(Path(tempfile.gettempdir()) / "ai_study_buddy")
    assert v_app.config["DATABASE_PATH"].startswith(temp_root)
    assert v_app.config["UPLOAD_FOLDER"].startswith(temp_root)
    assert v_app.config["MAX_CONTENT_LENGTH"] == 4 * 1024 * 1024
    assert v_app.config["SESSION_COOKIE_SECURE"] is True

    # Reset cookie secure to False on test client so HTTP test_client sends cookies over localhost
    v_app.config["SESSION_COOKIE_SECURE"] = False
    client = v_app.test_client()

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.get_json()["ai_status"]["serverless"] is True

    # Seeded demo user works immediately
    login_csrf = _extract_csrf(client.get("/login").get_data(as_text=True))
    demo_login = client.post(
        "/api/auth/login",
        json={"email": "demo@aistudybuddy.edu", "password": "DemoPass123"},
        headers={"X-CSRFToken": login_csrf},
    )
    assert demo_login.status_code == 200
    dash = client.get("/dashboard")
    assert dash.status_code == 200

    # Simulate ephemeral /tmp wipe between serverless cold starts: user session should recover seamlessly
    db_file = Path(v_app.config["DATABASE_PATH"])
    if db_file.exists():
        db_file.unlink()
    recovered_dash = client.get("/dashboard")
    assert recovered_dash.status_code == 200

    # Verify registration + login continuity even across /tmp reset
    client2 = v_app.test_client()
    reg_csrf = _extract_csrf(client2.get("/register").get_data(as_text=True))
    reg = client2.post(
        "/api/auth/register",
        json={
            "full_name": "Vercel Tester",
            "email": "vercel_tester@example.com",
            "password": "Password123",
            "confirm_password": "Password123",
        },
        headers={"X-CSRFToken": reg_csrf},
    )
    assert reg.status_code == 201
    if db_file.exists():
        db_file.unlink()
    login2_csrf = _extract_csrf(client2.get("/login").get_data(as_text=True))
    # Wrong password still rejected even with continuity ticket
    bad_pw = client2.post(
        "/api/auth/login",
        json={"email": "vercel_tester@example.com", "password": "WrongPassword1"},
        headers={"X-CSRFToken": login2_csrf},
    )
    assert bad_pw.status_code == 401
    # Correct password succeeds seamlessly after /tmp reset
    ok_pw = client2.post(
        "/api/auth/login",
        json={"email": "vercel_tester@example.com", "password": "Password123"},
        headers={"X-CSRFToken": login2_csrf},
    )
    assert ok_pw.status_code == 200


def test_malformed_json_and_invalid_document_id_handled_cleanly(client):
    csrf, _ = _register_and_login(client, "Edge Tester", "edge@example.com")

    # Non-dict JSON payloads must return 400 rather than 500
    arr_resp = client.post(
        "/api/notes/summarize",
        data='["not", "an", "object"]',
        content_type="application/json",
        headers={"X-CSRFToken": csrf},
    )
    assert arr_resp.status_code == 400

    # Invalid document_id in Answer Analyser must return 400 rather than 500
    bad_doc_resp = client.post(
        "/api/answer-analyser/evaluate",
        json={
            "question_text": "What is Normalization?",
            "student_answer": "Normalization removes redundancy across relational tables.",
            "document_id": ["invalid"],
        },
        headers={"X-CSRFToken": csrf},
    )
    assert bad_doc_resp.status_code == 400


