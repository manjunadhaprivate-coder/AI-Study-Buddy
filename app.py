import hashlib
import json
import os
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from dotenv import load_dotenv
from flask import (
    Flask,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.exceptions import RequestEntityTooLarge

from database.db_init import (
    BASE_DIR,
    DEMO_USER_EMAIL,
    DEMO_USER_PASSWORD,
    get_connection,
    get_db_path,
    get_default_upload_folder,
    get_or_create_subject,
    init_db,
    is_serverless_env,
    log_activity,
    normalize_subject_name,
    sync_student_progress,
)
from services.ai_service import (
    analyse_exam_answer,
    generate_mcqs,
    generate_revision_checklist,
    generate_study_notes,
    generate_two_mark_questions,
    get_ai_status,
)
from services.pdf_service import (
    PDFProcessingError,
    get_max_upload_bytes,
    process_and_save_pdf,
)
from utils.auth import (
    csrf_protected,
    get_csrf_token,
    hash_password,
    load_current_user,
    login_required,
    login_user_session,
    logout_user_session,
    make_demo_credential_digest,
    validate_email,
    validate_full_name,
    validate_password_strength,
    verify_demo_credential_digest,
    verify_password,
)

if not os.getenv("VERCEL"):
    load_dotenv(BASE_DIR / ".env")


def _resolve_secret_key() -> str:
    """Resolve Flask secret key from env or derive a stable demo fallback for stateless serverless."""
    configured = (os.getenv("FLASK_SECRET_KEY") or "").strip()
    if configured:
        return configured
    seed = f"ai-study-buddy-ps02:{os.getenv('VERCEL_PROJECT_ID', 'free-demo')}"
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()


def _resolve_cookie_secure(test_config: Optional[Dict[str, Any]]) -> bool:
    """Use Secure cookies automatically on HTTPS Vercel previews/prod, False locally."""
    if test_config and "SESSION_COOKIE_SECURE" in test_config:
        return bool(test_config["SESSION_COOKIE_SECURE"])
    raw = (os.getenv("SESSION_COOKIE_SECURE") or "").strip().lower()
    if raw in ("true", "1", "yes"):
        return True
    if raw in ("false", "0", "no"):
        return False
    return os.getenv("VERCEL_ENV") in ("production", "preview")


def _get_request_payload(allow_form: bool = False) -> Tuple[Optional[Dict[str, Any]], Optional[Any]]:
    """Parse JSON object payload safely (or form data if allowed), rejecting malformed non-dict JSON."""
    if request.is_json:
        parsed = request.get_json(silent=True)
        if parsed is None:
            return {}, None
        if not isinstance(parsed, dict):
            return None, (jsonify({"error": "Invalid JSON request body. Expected a JSON object."}), 400)
        return parsed, None
    if allow_form:
        return dict(request.form), None
    parsed = request.get_json(silent=True)
    if parsed is None:
        return {}, None
    if not isinstance(parsed, dict):
        return None, (jsonify({"error": "Invalid JSON request body. Expected a JSON object."}), 400)
    return parsed, None


def _resolve_source_text(
    conn,
    user_id: int,
    document_id: Optional[Any],
    raw_text: Optional[str],
    serverless_mode: bool = False,
) -> tuple[str, Optional[int], Optional[str]]:
    """Resolve study text from either a user-owned document or directly pasted text."""
    doc_id_int: Optional[int] = None
    doc_subject: Optional[str] = None
    cleaned = (raw_text or "").strip()

    if document_id not in (None, "", 0, "0"):
        try:
            doc_id_int = int(document_id)
        except (TypeError, ValueError):
            raise ValueError("Invalid document ID provided.")

        doc = conn.execute(
            "SELECT id, subject_name, extracted_text FROM uploaded_documents WHERE id = ? AND user_id = ?",
            (doc_id_int, user_id),
        ).fetchone()
        if not doc:
            # On ephemeral serverless instances (/tmp), if browser already provided source_text,
            # allow processing to proceed seamlessly while blocking empty cross-user ID probes.
            if serverless_mode and len(cleaned) >= 15:
                return cleaned, None, None
            raise LookupError("Selected document was not found for your account.")
        doc_subject = doc["subject_name"]
        if not cleaned:
            return str(doc["extracted_text"]), doc_id_int, doc_subject

    if len(cleaned) < 15:
        raise ValueError("Please provide at least 15 characters of study notes, syllabus topics, or select an uploaded document.")
    return cleaned, doc_id_int, doc_subject


def _build_checklist_payload(conn, user_id: int) -> Dict[str, Any]:
    """Fetch user's revision checklist items grouped with completion statistics."""
    rows = conn.execute(
        """
        SELECT id, subject_name, unit_name, topic_title, is_completed, source_type, generation_mode, created_at, updated_at
        FROM revision_checklist
        WHERE user_id = ?
        ORDER BY LOWER(subject_name) ASC, LOWER(unit_name) ASC, id ASC
        """,
        (user_id,),
    ).fetchall()

    items = [
        {
            "id": int(r["id"]),
            "subject_name": r["subject_name"],
            "unit_name": r["unit_name"],
            "topic_title": r["topic_title"],
            "is_completed": bool(r["is_completed"]),
            "source_type": r["source_type"],
            "generation_mode": r["generation_mode"],
            "created_at": r["created_at"],
            "updated_at": r["updated_at"],
        }
        for r in rows
    ]

    total = len(items)
    completed = sum(1 for item in items if item["is_completed"])
    pending = total - completed
    completion_percent = round((completed / total) * 100, 1) if total > 0 else 0.0

    by_subject: Dict[str, Dict[str, Any]] = {}
    for item in items:
        subj = item["subject_name"]
        if subj not in by_subject:
            by_subject[subj] = {"subject_name": subj, "total": 0, "completed": 0, "pending": 0, "percent": 0.0}
        by_subject[subj]["total"] += 1
        if item["is_completed"]:
            by_subject[subj]["completed"] += 1
        else:
            by_subject[subj]["pending"] += 1

    for stats in by_subject.values():
        stats["percent"] = round((stats["completed"] / stats["total"]) * 100, 1) if stats["total"] > 0 else 0.0

    return {
        "items": items,
        "summary": {
            "total": total,
            "completed": completed,
            "pending": pending,
            "completion_percent": completion_percent,
        },
        "subject_breakdown": list(by_subject.values()),
    }


def create_app(test_config: Optional[Dict[str, Any]] = None) -> Flask:
    """Create and configure the Flask application for both local and Vercel serverless execution."""
    app = Flask(
        __name__,
        template_folder=str(BASE_DIR / "templates"),
        static_folder=str(BASE_DIR / "static"),
    )

    serverless = is_serverless_env()
    try:
        lifetime_minutes = int(os.getenv("SESSION_LIFETIME_MINUTES", "120"))
    except ValueError:
        lifetime_minutes = 120

    max_bytes = get_max_upload_bytes()
    db_path = get_db_path()
    upload_folder = get_default_upload_folder()

    app.config.update(
        SECRET_KEY=_resolve_secret_key(),
        DATABASE_PATH=db_path,
        UPLOAD_FOLDER=upload_folder,
        MAX_CONTENT_LENGTH=max_bytes,
        PERMANENT_SESSION_LIFETIME=timedelta(minutes=lifetime_minutes),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=_resolve_cookie_secure(test_config),
        SERVERLESS_MODE=serverless,
    )

    if test_config:
        app.config.update(test_config)

    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    init_db(app.config["DATABASE_PATH"])

    @app.before_request
    def ensure_runtime_storage():
        """Ensure ephemeral /tmp SQLite DB and upload folder stay initialized if recycled."""
        if not os.path.exists(app.config["DATABASE_PATH"]):
            init_db(app.config["DATABASE_PATH"])
        os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    @app.context_processor
    def inject_template_context():
        return {
            "csrf_token": get_csrf_token,
            "current_user": load_current_user(),
            "ai_status": get_ai_status(),
            "max_upload_mb": round(app.config["MAX_CONTENT_LENGTH"] / (1024 * 1024), 1),
            "is_serverless": bool(app.config.get("SERVERLESS_MODE") or is_serverless_env()),
            "demo_account_enabled": os.getenv("SEED_DEMO_USER", "true").strip().lower() != "false",
            "demo_email": DEMO_USER_EMAIL,
            "demo_password": DEMO_USER_PASSWORD,
        }

    @app.errorhandler(RequestEntityTooLarge)
    def handle_file_too_large(_err):
        max_mb = round(app.config["MAX_CONTENT_LENGTH"] / (1024 * 1024), 1)
        return jsonify({"error": f"Uploaded file exceeds the {max_mb} MB size limit."}), 413

    @app.errorhandler(404)
    def handle_not_found(_err):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Requested API endpoint was not found."}), 404
        return render_template("index.html", page_title="Page Not Found"), 404

    @app.errorhandler(500)
    def handle_server_error(_err):
        if request.path.startswith("/api/"):
            return jsonify({"error": "An unexpected server error occurred. Please try again."}), 500
        return "Internal Server Error", 500

    # =========================================================================
    # Healthcheck & Page Routes
    # =========================================================================

    @app.route("/api/health", methods=["GET"])
    def api_health():
        return jsonify({"status": "ok", "ai_status": get_ai_status()})

    @app.route("/")
    def landing_page():
        user = load_current_user()
        return render_template("index.html", user=user)

    @app.route("/register")
    def register_page():
        if load_current_user():
            return redirect(url_for("dashboard_page"))
        return render_template("register.html")

    @app.route("/login")
    def login_page():
        if load_current_user():
            return redirect(url_for("dashboard_page"))
        registered = request.args.get("registered") == "1"
        logged_out = request.args.get("logged_out") == "1"
        return render_template("login.html", registered=registered, logged_out=logged_out)

    @app.route("/dashboard")
    @login_required
    def dashboard_page():
        user = load_current_user()
        show_welcome_popup = bool(session.pop("show_welcome_popup", False))
        return render_template(
            "dashboard.html",
            user=user,
            show_welcome_popup=show_welcome_popup,
        )

    @app.route("/logout", methods=["POST"])
    @csrf_protected
    def logout_route():
        logout_user_session()
        return redirect(url_for("login_page", logged_out="1"))

    # =========================================================================
    # Authentication API
    # =========================================================================

    @app.route("/api/auth/register", methods=["POST"])
    @csrf_protected
    def api_register():
        data, err_resp = _get_request_payload(allow_form=True)
        if err_resp:
            return err_resp

        ok_name, name_or_err = validate_full_name(data.get("full_name", ""))
        if not ok_name:
            return jsonify({"error": name_or_err}), 400

        ok_email, email_or_err = validate_email(data.get("email", ""))
        if not ok_email:
            return jsonify({"error": email_or_err}), 400

        password = data.get("password", "")
        confirm_password = data.get("confirm_password", "")

        ok_pw, pw_err = validate_password_strength(password)
        if not ok_pw:
            return jsonify({"error": pw_err}), 400

        if password != confirm_password:
            return jsonify({"error": "Password and confirm password do not match."}), 400

        conn = get_connection(app.config["DATABASE_PATH"])
        try:
            existing = conn.execute(
                "SELECT id FROM users WHERE LOWER(email) = LOWER(?)",
                (email_or_err,),
            ).fetchone()
            if existing:
                return jsonify({"error": "An account with this email address is already registered."}), 409

            pw_hash = hash_password(password)
            cursor = conn.execute(
                "INSERT INTO users (full_name, email, password_hash) VALUES (?, ?, ?)",
                (name_or_err, email_or_err, pw_hash),
            )
            new_user_id = int(cursor.lastrowid)
            log_activity(
                conn,
                new_user_id,
                "account",
                "Created AI Study Buddy account",
                f"Registered as {name_or_err}",
                "General",
            )
            conn.commit()

            # Store signed registration continuity digest in HttpOnly session for serverless cold starts
            if app.config.get("SERVERLESS_MODE") or is_serverless_env():
                session["demo_reg_ticket"] = {
                    "id": new_user_id,
                    "full_name": name_or_err,
                    "email": email_or_err,
                    "digest": make_demo_credential_digest(app.config["SECRET_KEY"], email_or_err, password),
                }

            return (
                jsonify(
                    {
                        "message": "Registration successful! Redirecting to login...",
                        "redirect": url_for("login_page", registered="1"),
                    }
                ),
                201,
            )
        finally:
            conn.close()

    @app.route("/api/auth/login", methods=["POST"])
    @csrf_protected
    def api_login():
        data, err_resp = _get_request_payload(allow_form=True)
        if err_resp:
            return err_resp

        ok_email, email_or_err = validate_email(data.get("email", ""))
        if not ok_email:
            return jsonify({"error": email_or_err}), 400

        password = data.get("password", "")
        if not password:
            return jsonify({"error": "Password is required."}), 400

        conn = get_connection(app.config["DATABASE_PATH"])
        try:
            user_row = conn.execute(
                "SELECT id, full_name, email, password_hash FROM users WHERE LOWER(email) = LOWER(?)",
                (email_or_err,),
            ).fetchone()

            if not user_row and (app.config.get("SERVERLESS_MODE") or is_serverless_env()):
                ticket = session.get("demo_reg_ticket")
                if (
                    isinstance(ticket, dict)
                    and ticket.get("email", "").lower() == email_or_err
                    and verify_demo_credential_digest(
                        app.config["SECRET_KEY"], email_or_err, password, ticket.get("digest", "")
                    )
                ):
                    pw_hash = hash_password(password)
                    conn.execute(
                        "INSERT OR IGNORE INTO users (id, full_name, email, password_hash) VALUES (?, ?, ?, ?)",
                        (int(ticket["id"]), ticket["full_name"], email_or_err, pw_hash),
                    )
                    conn.commit()
                    user_row = conn.execute(
                        "SELECT id, full_name, email, password_hash FROM users WHERE LOWER(email) = LOWER(?)",
                        (email_or_err,),
                    ).fetchone()

            if not user_row or not verify_password(user_row["password_hash"], password):
                return jsonify({"error": "Invalid email address or password."}), 401

            conn.execute(
                "UPDATE users SET last_login_at = CURRENT_TIMESTAMP WHERE id = ?",
                (user_row["id"],),
            )
            conn.commit()

            user_dict = {
                "id": int(user_row["id"]),
                "full_name": user_row["full_name"],
                "email": user_row["email"],
            }
            login_user_session(user_dict)
            return jsonify(
                {
                    "message": "Login successful! Loading your study dashboard...",
                    "user": user_dict,
                    "redirect": url_for("dashboard_page"),
                }
            )
        finally:
            conn.close()

    @app.route("/api/auth/logout", methods=["POST"])
    @csrf_protected
    def api_logout():
        logout_user_session()
        return jsonify({"message": "You have been logged out securely.", "redirect": url_for("login_page", logged_out="1")})

    @app.route("/api/auth/session", methods=["GET"])
    def api_session_status():
        user = load_current_user()
        if not user:
            return jsonify({"authenticated": False}), 401
        return jsonify({"authenticated": True, "user": user, "ai_status": get_ai_status()})

    # =========================================================================
    # Module 1: Dashboard Overview API
    # =========================================================================

    @app.route("/api/dashboard/overview", methods=["GET"])
    @login_required
    def api_dashboard_overview():
        user = load_current_user()
        user_id = int(user["id"])

        conn = get_connection(app.config["DATABASE_PATH"])
        try:
            sync_student_progress(conn, user_id)
            conn.commit()

            checklist_data = _build_checklist_payload(conn, user_id)
            subject_rows = conn.execute(
                """
                SELECT subject_name, total_topics, completed_topics, pending_topics,
                       progress_percent, quizzes_taken, avg_quiz_score, updated_at
                FROM student_progress
                WHERE user_id = ?
                ORDER BY LOWER(subject_name) ASC
                """,
                (user_id,),
            ).fetchall()

            counts = conn.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM subjects WHERE user_id = ?) AS total_subjects,
                    (SELECT COUNT(*) FROM uploaded_documents WHERE user_id = ?) AS total_documents,
                    (SELECT COUNT(*) FROM study_notes WHERE user_id = ?) AS total_notes,
                    (SELECT COUNT(*) FROM generated_questions WHERE user_id = ?) AS total_two_mark,
                    (SELECT COUNT(*) FROM quiz_results WHERE user_id = ?) AS total_quizzes
                """,
                (user_id, user_id, user_id, user_id, user_id),
            ).fetchone()

            activities = conn.execute(
                """
                SELECT id, activity_type, title, details, subject_name, created_at
                FROM learning_activities
                WHERE user_id = ?
                ORDER BY id DESC
                LIMIT 12
                """,
                (user_id,),
            ).fetchall()

            summary = checklist_data["summary"]
            return jsonify(
                {
                    "user": {
                        "id": user_id,
                        "full_name": user["full_name"],
                        "email": user["email"],
                    },
                    "ai_status": get_ai_status(),
                    "stats": {
                        "total_subjects": int(counts["total_subjects"] or 0),
                        "total_topics": summary["total"],
                        "completed_topics": summary["completed"],
                        "pending_topics": summary["pending"],
                        "progress_percent": summary["completion_percent"],
                        "total_documents": int(counts["total_documents"] or 0),
                        "total_notes": int(counts["total_notes"] or 0),
                        "total_two_mark_questions": int(counts["total_two_mark"] or 0),
                        "total_quizzes": int(counts["total_quizzes"] or 0),
                    },
                    "subjects": [dict(r) for r in subject_rows],
                    "recent_activities": [dict(r) for r in activities],
                }
            )
        finally:
            conn.close()

    # =========================================================================
    # Module 2: PDF Upload & Pasted Notes API
    # =========================================================================

    @app.route("/api/materials", methods=["GET"])
    @login_required
    def api_list_materials():
        user_id = int(load_current_user()["id"])
        conn = get_connection(app.config["DATABASE_PATH"])
        try:
            rows = conn.execute(
                """
                SELECT id, subject_name, original_filename, file_size, page_count,
                       source_type, SUBSTR(extracted_text, 1, 240) AS preview_text,
                       LENGTH(extracted_text) AS char_count, created_at
                FROM uploaded_documents
                WHERE user_id = ?
                ORDER BY id DESC
                """,
                (user_id,),
            ).fetchall()
            return jsonify({"materials": [dict(r) for r in rows]})
        finally:
            conn.close()

    @app.route("/api/materials/<int:doc_id>", methods=["GET"])
    @login_required
    def api_get_material(doc_id: int):
        user_id = int(load_current_user()["id"])
        conn = get_connection(app.config["DATABASE_PATH"])
        try:
            row = conn.execute(
                """
                SELECT id, subject_name, original_filename, file_size, page_count,
                       extracted_text, source_type, created_at
                FROM uploaded_documents
                WHERE id = ? AND user_id = ?
                """,
                (doc_id, user_id),
            ).fetchone()
            if not row:
                return jsonify({"error": "Study material not found."}), 404
            return jsonify({"material": dict(row)})
        finally:
            conn.close()

    @app.route("/api/materials/<int:doc_id>", methods=["DELETE"])
    @login_required
    @csrf_protected
    def api_delete_material(doc_id: int):
        user_id = int(load_current_user()["id"])
        conn = get_connection(app.config["DATABASE_PATH"])
        try:
            row = conn.execute(
                "SELECT id, stored_filename, source_type FROM uploaded_documents WHERE id = ? AND user_id = ?",
                (doc_id, user_id),
            ).fetchone()
            if not row:
                return jsonify({"error": "Study material not found."}), 404

            if row["source_type"] == "pdf" and row["stored_filename"]:
                candidate = Path(app.config["UPLOAD_FOLDER"]) / f"user_{user_id}" / row["stored_filename"]
                if candidate.is_file():
                    candidate.unlink()

            conn.execute("DELETE FROM uploaded_documents WHERE id = ? AND user_id = ?", (doc_id, user_id))
            conn.commit()
            return jsonify({"message": "Study material deleted."})
        finally:
            conn.close()

    @app.route("/api/materials/upload-pdf", methods=["POST"])
    @login_required
    @csrf_protected
    def api_upload_pdf():
        user_id = int(load_current_user()["id"])
        subject_input = request.form.get("subject_name", "General")
        uploaded_file = request.files.get("file")

        try:
            extracted = process_and_save_pdf(
                uploaded_file,
                app.config["UPLOAD_FOLDER"],
                user_id,
                max_bytes=app.config["MAX_CONTENT_LENGTH"],
            )
        except PDFProcessingError as exc:
            return jsonify({"error": str(exc)}), 400

        conn = get_connection(app.config["DATABASE_PATH"])
        try:
            subject_id, canonical_subject = get_or_create_subject(conn, user_id, subject_input)
            cursor = conn.execute(
                """
                INSERT INTO uploaded_documents (
                    user_id, subject_id, subject_name, original_filename, stored_filename,
                    file_size, page_count, extracted_text, source_type
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pdf')
                """,
                (
                    user_id,
                    subject_id,
                    canonical_subject,
                    extracted.original_filename,
                    extracted.stored_filename,
                    extracted.file_size,
                    extracted.page_count,
                    extracted.extracted_text,
                ),
            )
            doc_id = int(cursor.lastrowid)
            log_activity(
                conn,
                user_id,
                "pdf_upload",
                f"Uploaded PDF: {extracted.original_filename}",
                f"Extracted {extracted.page_count} page(s) for {canonical_subject}",
                canonical_subject,
            )
            sync_student_progress(conn, user_id)
            conn.commit()

            return (
                jsonify(
                    {
                        "message": "PDF uploaded and text extracted successfully.",
                        "material": {
                            "id": doc_id,
                            "subject_name": canonical_subject,
                            "original_filename": extracted.original_filename,
                            "file_size": extracted.file_size,
                            "page_count": extracted.page_count,
                            "extracted_text": extracted.extracted_text,
                            "source_type": "pdf",
                        },
                    }
                ),
                201,
            )
        finally:
            conn.close()

    @app.route("/api/materials/paste-notes", methods=["POST"])
    @login_required
    @csrf_protected
    def api_paste_notes():
        user_id = int(load_current_user()["id"])
        data, err_resp = _get_request_payload()
        if err_resp:
            return err_resp

        title = " ".join((data.get("title") or "").strip().split())[:100] or "Pasted Lecture Notes"
        subject_input = data.get("subject_name", "General")
        content = (data.get("content") or "").strip()

        if len(content) < 15:
            return jsonify({"error": "Please enter at least 15 characters of lecture notes."}), 400

        conn = get_connection(app.config["DATABASE_PATH"])
        try:
            subject_id, canonical_subject = get_or_create_subject(conn, user_id, subject_input)
            cursor = conn.execute(
                """
                INSERT INTO uploaded_documents (
                    user_id, subject_id, subject_name, original_filename, stored_filename,
                    file_size, page_count, extracted_text, source_type
                )
                VALUES (?, ?, ?, ?, '', ?, 1, ?, 'pasted')
                """,
                (
                    user_id,
                    subject_id,
                    canonical_subject,
                    title,
                    len(content.encode("utf-8")),
                    content,
                ),
            )
            doc_id = int(cursor.lastrowid)
            log_activity(
                conn,
                user_id,
                "pdf_upload",
                f"Saved lecture notes: {title}",
                f"Saved {len(content)} characters under {canonical_subject}",
                canonical_subject,
            )
            sync_student_progress(conn, user_id)
            conn.commit()
            return (
                jsonify(
                    {
                        "message": "Lecture notes saved to your study workspace.",
                        "material": {
                            "id": doc_id,
                            "subject_name": canonical_subject,
                            "original_filename": title,
                            "file_size": len(content.encode("utf-8")),
                            "page_count": 1,
                            "extracted_text": content,
                            "source_type": "pasted",
                        },
                    }
                ),
                201,
            )
        finally:
            conn.close()

    # =========================================================================
    # Module 3: AI Notes Summarizer API
    # =========================================================================

    @app.route("/api/notes", methods=["GET"])
    @login_required
    def api_list_notes():
        user_id = int(load_current_user()["id"])
        conn = get_connection(app.config["DATABASE_PATH"])
        try:
            rows = conn.execute(
                """
                SELECT id, subject_name, title, summary_markdown, key_concepts_json,
                       generation_mode, provider_label, created_at
                FROM study_notes
                WHERE user_id = ?
                ORDER BY id DESC
                """,
                (user_id,),
            ).fetchall()
            notes = []
            for r in rows:
                d = dict(r)
                d["key_concepts"] = json.loads(d.pop("key_concepts_json") or "[]")
                notes.append(d)
            return jsonify({"notes": notes})
        finally:
            conn.close()

    @app.route("/api/notes/summarize", methods=["POST"])
    @login_required
    @csrf_protected
    def api_summarize_notes():
        user_id = int(load_current_user()["id"])
        data, err_resp = _get_request_payload()
        if err_resp:
            return err_resp

        title = (data.get("title") or "").strip()
        subject_input = data.get("subject_name", "")

        conn = get_connection(app.config["DATABASE_PATH"])
        try:
            try:
                source_text, doc_id, doc_subject = _resolve_source_text(
                    conn,
                    user_id,
                    data.get("document_id"),
                    data.get("source_text"),
                    serverless_mode=bool(app.config.get("SERVERLESS_MODE") or is_serverless_env()),
                )
            except LookupError as exc:
                return jsonify({"error": str(exc)}), 404
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400

            subject_id, canonical_subject = get_or_create_subject(
                conn, user_id, subject_input or doc_subject or "General"
            )
            result = generate_study_notes(source_text, canonical_subject, title)

            cursor = conn.execute(
                """
                INSERT INTO study_notes (
                    user_id, subject_id, document_id, subject_name, title,
                    source_excerpt, summary_markdown, key_concepts_json,
                    generation_mode, provider_label
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    subject_id,
                    doc_id,
                    canonical_subject,
                    result["title"],
                    source_text[:300],
                    result["summary_markdown"],
                    json.dumps(result["key_concepts"]),
                    result["mode"],
                    result["provider_label"],
                ),
            )
            note_id = int(cursor.lastrowid)
            log_activity(
                conn,
                user_id,
                "notes_summary",
                f"Generated study notes: {result['title']}",
                f"{result['provider_label']} • {canonical_subject}",
                canonical_subject,
            )
            sync_student_progress(conn, user_id)
            conn.commit()

            return (
                jsonify(
                    {
                        "note": {
                            "id": note_id,
                            "subject_name": canonical_subject,
                            "title": result["title"],
                            "summary_markdown": result["summary_markdown"],
                            "key_concepts": result["key_concepts"],
                            "generation_mode": result["mode"],
                            "provider_label": result["provider_label"],
                        },
                        "notice": result.get("notice"),
                    }
                ),
                201,
            )
        finally:
            conn.close()

    @app.route("/api/notes/<int:note_id>", methods=["DELETE"])
    @login_required
    @csrf_protected
    def api_delete_note(note_id: int):
        user_id = int(load_current_user()["id"])
        conn = get_connection(app.config["DATABASE_PATH"])
        try:
            cur = conn.execute("DELETE FROM study_notes WHERE id = ? AND user_id = ?", (note_id, user_id))
            conn.commit()
            if cur.rowcount == 0:
                return jsonify({"error": "Study note not found."}), 404
            return jsonify({"message": "Note deleted."})
        finally:
            conn.close()

    # =========================================================================
    # Module 4: 2-Mark Question Generator API
    # =========================================================================

    @app.route("/api/two-mark", methods=["GET"])
    @login_required
    def api_list_two_mark():
        user_id = int(load_current_user()["id"])
        conn = get_connection(app.config["DATABASE_PATH"])
        try:
            rows = conn.execute(
                """
                SELECT id, subject_name, unit_name, question_text, answer_text, marks,
                       generation_mode, provider_label, created_at
                FROM generated_questions
                WHERE user_id = ?
                ORDER BY id DESC
                """,
                (user_id,),
            ).fetchall()
            return jsonify({"questions": [dict(r) for r in rows]})
        finally:
            conn.close()

    @app.route("/api/two-mark/generate", methods=["POST"])
    @login_required
    @csrf_protected
    def api_generate_two_mark():
        user_id = int(load_current_user()["id"])
        data, err_resp = _get_request_payload()
        if err_resp:
            return err_resp

        subject_input = data.get("subject_name", "")
        unit_name = " ".join((data.get("unit_name") or "Unit 1").strip().split())[:60] or "Unit 1"
        try:
            count = int(data.get("count", 6))
        except (TypeError, ValueError):
            count = 6

        conn = get_connection(app.config["DATABASE_PATH"])
        try:
            try:
                source_text, doc_id, doc_subject = _resolve_source_text(
                    conn,
                    user_id,
                    data.get("document_id"),
                    data.get("source_text"),
                    serverless_mode=bool(app.config.get("SERVERLESS_MODE") or is_serverless_env()),
                )
            except LookupError as exc:
                return jsonify({"error": str(exc)}), 404
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400

            subject_id, canonical_subject = get_or_create_subject(
                conn, user_id, subject_input or doc_subject or "General"
            )
            result = generate_two_mark_questions(source_text, canonical_subject, unit_name, count)

            saved_items = []
            for item in result["questions"]:
                cursor = conn.execute(
                    """
                    INSERT INTO generated_questions (
                        user_id, subject_id, document_id, subject_name, unit_name,
                        question_text, answer_text, marks, generation_mode, provider_label
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, 2, ?, ?)
                    """,
                    (
                        user_id,
                        subject_id,
                        doc_id,
                        canonical_subject,
                        item["unit_name"],
                        item["question"],
                        item["answer"],
                        result["mode"],
                        result["provider_label"],
                    ),
                )
                saved_items.append(
                    {
                        "id": int(cursor.lastrowid),
                        "subject_name": canonical_subject,
                        "unit_name": item["unit_name"],
                        "question_text": item["question"],
                        "answer_text": item["answer"],
                        "marks": 2,
                        "generation_mode": result["mode"],
                        "provider_label": result["provider_label"],
                    }
                )

            log_activity(
                conn,
                user_id,
                "two_mark_qa",
                f"Generated {len(saved_items)} 2-mark questions ({canonical_subject})",
                f"{unit_name} • {result['provider_label']}",
                canonical_subject,
            )
            sync_student_progress(conn, user_id)
            conn.commit()

            return (
                jsonify(
                    {
                        "questions": saved_items,
                        "subject_name": canonical_subject,
                        "unit_name": unit_name,
                        "generation_mode": result["mode"],
                        "provider_label": result["provider_label"],
                        "notice": result.get("notice"),
                    }
                ),
                201,
            )
        finally:
            conn.close()

    @app.route("/api/two-mark/<int:q_id>", methods=["DELETE"])
    @login_required
    @csrf_protected
    def api_delete_two_mark(q_id: int):
        user_id = int(load_current_user()["id"])
        conn = get_connection(app.config["DATABASE_PATH"])
        try:
            cur = conn.execute("DELETE FROM generated_questions WHERE id = ? AND user_id = ?", (q_id, user_id))
            conn.commit()
            if cur.rowcount == 0:
                return jsonify({"error": "Question not found."}), 404
            return jsonify({"message": "Question deleted."})
        finally:
            conn.close()

    # =========================================================================
    # Module 5: Randomized MCQ Generator & Quiz API
    # =========================================================================

    @app.route("/api/mcq/generate", methods=["POST"])
    @login_required
    @csrf_protected
    def api_generate_mcq():
        user_id = int(load_current_user()["id"])
        data, err_resp = _get_request_payload()
        if err_resp:
            return err_resp

        subject_input = data.get("subject_name", "")
        try:
            count = int(data.get("count", 5))
        except (TypeError, ValueError):
            count = 5

        conn = get_connection(app.config["DATABASE_PATH"])
        try:
            try:
                source_text, _doc_id, doc_subject = _resolve_source_text(
                    conn,
                    user_id,
                    data.get("document_id"),
                    data.get("source_text"),
                    serverless_mode=bool(app.config.get("SERVERLESS_MODE") or is_serverless_env()),
                )
            except LookupError as exc:
                return jsonify({"error": str(exc)}), 404
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400

            _sid, canonical_subject = get_or_create_subject(
                conn, user_id, subject_input or doc_subject or "General"
            )
            result = generate_mcqs(source_text, canonical_subject, count)
            quiz_session_id = uuid.uuid4().hex

            public_questions = []
            for item in result["questions"]:
                cursor = conn.execute(
                    """
                    INSERT INTO mcq_questions (
                        user_id, quiz_session_id, subject_name, question_text,
                        options_json, correct_answer, explanation, generation_mode
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        user_id,
                        quiz_session_id,
                        canonical_subject,
                        item["question"],
                        json.dumps(item["options"]),
                        item["correct_answer"],
                        item["explanation"],
                        result["mode"],
                    ),
                )
                public_questions.append(
                    {
                        "id": int(cursor.lastrowid),
                        "question": item["question"],
                        "options": item["options"],
                    }
                )

            sync_student_progress(conn, user_id)
            conn.commit()

            return (
                jsonify(
                    {
                        "quiz_session_id": quiz_session_id,
                        "subject_name": canonical_subject,
                        "questions": public_questions,
                        "generation_mode": result["mode"],
                        "provider_label": result["provider_label"],
                        "notice": result.get("notice"),
                    }
                ),
                201,
            )
        finally:
            conn.close()

    @app.route("/api/mcq/submit", methods=["POST"])
    @login_required
    @csrf_protected
    def api_submit_mcq():
        user_id = int(load_current_user()["id"])
        data, err_resp = _get_request_payload()
        if err_resp:
            return err_resp

        quiz_session_id = (data.get("quiz_session_id") or "").strip()
        user_answers = data.get("answers") or {}

        if not quiz_session_id or not isinstance(user_answers, dict):
            return jsonify({"error": "Quiz session ID and answers are required."}), 400

        conn = get_connection(app.config["DATABASE_PATH"])
        try:
            q_rows = conn.execute(
                """
                SELECT id, subject_name, question_text, options_json, correct_answer, explanation, generation_mode
                FROM mcq_questions
                WHERE user_id = ? AND quiz_session_id = ?
                ORDER BY id ASC
                """,
                (user_id, quiz_session_id),
            ).fetchall()

            if not q_rows:
                return jsonify({"error": "Quiz session not found for your account."}), 404

            existing_result = conn.execute(
                "SELECT id FROM quiz_results WHERE user_id = ? AND quiz_session_id = ?",
                (user_id, quiz_session_id),
            ).fetchone()
            if existing_result:
                return jsonify({"error": "This quiz attempt has already been submitted."}), 409

            subject_name = q_rows[0]["subject_name"]
            generation_mode = q_rows[0]["generation_mode"]
            subject_id, canonical_subject = get_or_create_subject(conn, user_id, subject_name)

            total_questions = len(q_rows)
            correct_count = 0
            review = []

            for row in q_rows:
                qid_str = str(row["id"])
                selected = str(user_answers.get(qid_str, user_answers.get(row["id"], "")) or "")
                correct_ans = str(row["correct_answer"])
                is_correct = selected == correct_ans
                if is_correct:
                    correct_count += 1
                review.append(
                    {
                        "question_id": int(row["id"]),
                        "question": row["question_text"],
                        "options": json.loads(row["options_json"]),
                        "selected_answer": selected,
                        "correct_answer": correct_ans,
                        "is_correct": is_correct,
                        "explanation": row["explanation"],
                    }
                )

            score_percent = round((correct_count / total_questions) * 100, 1) if total_questions > 0 else 0.0

            cursor = conn.execute(
                """
                INSERT INTO quiz_results (
                    user_id, subject_id, quiz_session_id, subject_name,
                    total_questions, correct_count, score_percent, answers_json, generation_mode
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    subject_id,
                    quiz_session_id,
                    canonical_subject,
                    total_questions,
                    correct_count,
                    score_percent,
                    json.dumps(review),
                    generation_mode,
                ),
            )
            result_id = int(cursor.lastrowid)

            log_activity(
                conn,
                user_id,
                "mcq_quiz",
                f"Completed {canonical_subject} MCQ Quiz ({correct_count}/{total_questions})",
                f"Scored {score_percent}%",
                canonical_subject,
            )
            sync_student_progress(conn, user_id)
            conn.commit()

            return jsonify(
                {
                    "result": {
                        "id": result_id,
                        "quiz_session_id": quiz_session_id,
                        "subject_name": canonical_subject,
                        "total_questions": total_questions,
                        "correct_count": correct_count,
                        "score_percent": score_percent,
                        "generation_mode": generation_mode,
                        "review": review,
                    }
                }
            )
        finally:
            conn.close()

    @app.route("/api/mcq/history", methods=["GET"])
    @login_required
    def api_mcq_history():
        user_id = int(load_current_user()["id"])
        conn = get_connection(app.config["DATABASE_PATH"])
        try:
            rows = conn.execute(
                """
                SELECT id, quiz_session_id, subject_name, total_questions, correct_count,
                       score_percent, generation_mode, completed_at
                FROM quiz_results
                WHERE user_id = ?
                ORDER BY id DESC
                LIMIT 20
                """,
                (user_id,),
            ).fetchall()
            return jsonify({"results": [dict(r) for r in rows]})
        finally:
            conn.close()

    # =========================================================================
    # Quick Revision Checklist API
    # =========================================================================

    @app.route("/api/checklist", methods=["GET"])
    @login_required
    def api_get_checklist():
        user_id = int(load_current_user()["id"])
        conn = get_connection(app.config["DATABASE_PATH"])
        try:
            return jsonify(_build_checklist_payload(conn, user_id))
        finally:
            conn.close()

    @app.route("/api/checklist/generate", methods=["POST"])
    @login_required
    @csrf_protected
    def api_generate_checklist():
        user_id = int(load_current_user()["id"])
        data, err_resp = _get_request_payload()
        if err_resp:
            return err_resp

        subject_input = data.get("subject_name", "")
        source_type = data.get("source_type") or ("pdf" if data.get("document_id") else "manual")

        conn = get_connection(app.config["DATABASE_PATH"])
        try:
            try:
                source_text, _doc_id, doc_subject = _resolve_source_text(
                    conn,
                    user_id,
                    data.get("document_id"),
                    data.get("source_text"),
                    serverless_mode=bool(app.config.get("SERVERLESS_MODE") or is_serverless_env()),
                )
            except LookupError as exc:
                return jsonify({"error": str(exc)}), 404
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400

            subject_id, canonical_subject = get_or_create_subject(
                conn, user_id, subject_input or doc_subject or "General"
            )
            result = generate_revision_checklist(source_text, canonical_subject)

            existing_rows = conn.execute(
                """
                SELECT LOWER(unit_name) AS u, LOWER(topic_title) AS t
                FROM revision_checklist
                WHERE user_id = ? AND LOWER(subject_name) = LOWER(?)
                """,
                (user_id, canonical_subject),
            ).fetchall()
            existing_keys = {(r["u"], r["t"]) for r in existing_rows}

            added_count = 0
            for item in result["items"]:
                key = (item["unit_name"].lower(), item["topic_title"].lower())
                if key in existing_keys:
                    continue
                existing_keys.add(key)
                conn.execute(
                    """
                    INSERT INTO revision_checklist (
                        user_id, subject_id, subject_name, unit_name, topic_title,
                        is_completed, source_type, generation_mode
                    )
                    VALUES (?, ?, ?, ?, ?, 0, ?, ?)
                    """,
                    (
                        user_id,
                        subject_id,
                        canonical_subject,
                        item["unit_name"],
                        item["topic_title"],
                        source_type,
                        result["mode"],
                    ),
                )
                added_count += 1

            log_activity(
                conn,
                user_id,
                "checklist",
                f"Generated revision checklist for {canonical_subject}",
                f"Added {added_count} topic(s) • {result['provider_label']}",
                canonical_subject,
            )
            sync_student_progress(conn, user_id)
            conn.commit()

            payload = _build_checklist_payload(conn, user_id)
            payload["added_count"] = added_count
            payload["generation_mode"] = result["mode"]
            payload["provider_label"] = result["provider_label"]
            payload["notice"] = result.get("notice")
            return jsonify(payload), 201
        finally:
            conn.close()

    @app.route("/api/checklist/items", methods=["POST"])
    @login_required
    @csrf_protected
    def api_add_checklist_item():
        user_id = int(load_current_user()["id"])
        data, err_resp = _get_request_payload()
        if err_resp:
            return err_resp

        topic_title = " ".join((data.get("topic_title") or "").strip().split())[:150]
        unit_name = " ".join((data.get("unit_name") or "Unit 1").strip().split())[:60] or "Unit 1"
        subject_input = data.get("subject_name", "General")

        if len(topic_title) < 2:
            return jsonify({"error": "Topic title must be at least 2 characters."}), 400

        conn = get_connection(app.config["DATABASE_PATH"])
        try:
            subject_id, canonical_subject = get_or_create_subject(conn, user_id, subject_input)
            conn.execute(
                """
                INSERT INTO revision_checklist (
                    user_id, subject_id, subject_name, unit_name, topic_title,
                    is_completed, source_type, generation_mode
                )
                VALUES (?, ?, ?, ?, ?, 0, 'manual', 'manual')
                """,
                (user_id, subject_id, canonical_subject, unit_name, topic_title),
            )
            sync_student_progress(conn, user_id)
            conn.commit()
            return jsonify(_build_checklist_payload(conn, user_id)), 201
        finally:
            conn.close()

    @app.route("/api/checklist/items/<int:item_id>", methods=["PATCH"])
    @login_required
    @csrf_protected
    def api_toggle_checklist_item(item_id: int):
        user_id = int(load_current_user()["id"])
        data, err_resp = _get_request_payload()
        if err_resp:
            return err_resp

        if "is_completed" not in data:
            return jsonify({"error": "is_completed boolean is required."}), 400

        completed_int = 1 if bool(data["is_completed"]) else 0
        conn = get_connection(app.config["DATABASE_PATH"])
        try:
            row = conn.execute(
                "SELECT id, subject_name, topic_title FROM revision_checklist WHERE id = ? AND user_id = ?",
                (item_id, user_id),
            ).fetchone()
            if not row:
                return jsonify({"error": "Checklist item not found."}), 404

            conn.execute(
                "UPDATE revision_checklist SET is_completed = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ? AND user_id = ?",
                (completed_int, item_id, user_id),
            )
            if completed_int == 1:
                log_activity(
                    conn,
                    user_id,
                    "checklist",
                    f"Completed topic: {row['topic_title']}",
                    f"Marked complete in {row['subject_name']}",
                    row["subject_name"],
                )
            sync_student_progress(conn, user_id)
            conn.commit()
            return jsonify(_build_checklist_payload(conn, user_id))
        finally:
            conn.close()

    @app.route("/api/checklist/items/<int:item_id>", methods=["DELETE"])
    @login_required
    @csrf_protected
    def api_delete_checklist_item(item_id: int):
        user_id = int(load_current_user()["id"])
        conn = get_connection(app.config["DATABASE_PATH"])
        try:
            cur = conn.execute(
                "DELETE FROM revision_checklist WHERE id = ? AND user_id = ?",
                (item_id, user_id),
            )
            if cur.rowcount == 0:
                return jsonify({"error": "Checklist item not found."}), 404
            sync_student_progress(conn, user_id)
            conn.commit()
            return jsonify(_build_checklist_payload(conn, user_id))
        finally:
            conn.close()

    # =========================================================================
    # Module 7: AI Answer Analyser API
    # =========================================================================

    @app.route("/api/answer-analyser/evaluate", methods=["POST"])
    @login_required
    @csrf_protected
    def api_analyse_answer():
        user_id = int(load_current_user()["id"])
        data, err_resp = _get_request_payload()
        if err_resp:
            return err_resp

        question_text = (data.get("question_text") or "").strip()
        student_answer = (data.get("student_answer") or "").strip()
        reference_notes = (data.get("reference_notes") or "").strip()
        subject_name = normalize_subject_name(data.get("subject_name"))

        try:
            max_marks = int(data.get("max_marks", 10))
        except (TypeError, ValueError):
            max_marks = 10

        if len(question_text) < 5:
            return jsonify({"error": "Please enter the examination question (at least 5 characters)."}), 400
        if len(student_answer) < 10:
            return jsonify({"error": "Please paste your answer (at least 10 characters) for analysis."}), 400

        raw_doc_id = data.get("document_id")
        doc_id_int: Optional[int] = None
        if raw_doc_id not in (None, "", 0, "0"):
            try:
                doc_id_int = int(raw_doc_id)
            except (TypeError, ValueError):
                return jsonify({"error": "Invalid document ID provided."}), 400

        conn = get_connection(app.config["DATABASE_PATH"])
        try:
            if doc_id_int is not None and not reference_notes:
                doc = conn.execute(
                    "SELECT extracted_text, subject_name FROM uploaded_documents WHERE id = ? AND user_id = ?",
                    (doc_id_int, user_id),
                ).fetchone()
                if doc:
                    reference_notes = doc["extracted_text"]
                    if subject_name == "General":
                        subject_name = doc["subject_name"]

            analysis = analyse_exam_answer(question_text, student_answer, max_marks, reference_notes)
            log_activity(
                conn,
                user_id,
                "answer_analysis",
                f"Analysed {analysis['max_marks']}-mark exam answer",
                f"Indicative score: {analysis['indicative_marks']}/{analysis['max_marks']} ({analysis['provider_label']})",
                subject_name,
            )
            conn.commit()
            return jsonify({"analysis": analysis})
        finally:
            conn.close()

    # =========================================================================
    # Module 8: Learning Performance Overview API
    # =========================================================================

    @app.route("/api/performance", methods=["GET"])
    @login_required
    def api_performance_overview():
        user_id = int(load_current_user()["id"])
        conn = get_connection(app.config["DATABASE_PATH"])
        try:
            sync_student_progress(conn, user_id)
            conn.commit()

            checklist_data = _build_checklist_payload(conn, user_id)
            quiz_rows = conn.execute(
                """
                SELECT id, quiz_session_id, subject_name, total_questions, correct_count,
                       score_percent, generation_mode, completed_at
                FROM quiz_results
                WHERE user_id = ?
                ORDER BY id DESC
                """,
                (user_id,),
            ).fetchall()

            subject_rows = conn.execute(
                """
                SELECT subject_name, total_topics, completed_topics, pending_topics,
                       progress_percent, quizzes_taken, avg_quiz_score, updated_at
                FROM student_progress
                WHERE user_id = ?
                ORDER BY LOWER(subject_name) ASC
                """,
                (user_id,),
            ).fetchall()

            activities = conn.execute(
                """
                SELECT id, activity_type, title, details, subject_name, created_at
                FROM learning_activities
                WHERE user_id = ?
                ORDER BY id DESC
                LIMIT 20
                """,
                (user_id,),
            ).fetchall()

            scores = [float(r["score_percent"]) for r in quiz_rows]
            avg_score = round(sum(scores) / len(scores), 1) if scores else 0.0
            best_score = round(max(scores), 1) if scores else 0.0

            return jsonify(
                {
                    "data_source": "ACTUAL_STUDENT_DATABASE",
                    "is_sample_data": False,
                    "summary": {
                        "quizzes_taken": len(quiz_rows),
                        "average_score": avg_score,
                        "best_score": best_score,
                        "total_topics": checklist_data["summary"]["total"],
                        "completed_topics": checklist_data["summary"]["completed"],
                        "pending_topics": checklist_data["summary"]["pending"],
                        "overall_completion_percent": checklist_data["summary"]["completion_percent"],
                    },
                    "subject_progress": [dict(r) for r in subject_rows],
                    "quiz_history": [dict(r) for r in quiz_rows],
                    "recent_activities": [dict(r) for r in activities],
                    "sample_reference": {
                        "is_sample_data": True,
                        "label": "SAMPLE DATA (Reference Preview Only — Not Your Actual Records)",
                        "summary": {
                            "quizzes_taken": 6,
                            "average_score": 82.5,
                            "best_score": 95.0,
                            "total_topics": 18,
                            "completed_topics": 13,
                            "pending_topics": 5,
                            "overall_completion_percent": 72.2,
                        },
                        "subject_progress": [
                            {"subject_name": "Java Programming (Sample)", "completed_topics": 6, "pending_topics": 2, "progress_percent": 75.0, "avg_quiz_score": 85.0},
                            {"subject_name": "Database Systems (Sample)", "completed_topics": 4, "pending_topics": 2, "progress_percent": 66.7, "avg_quiz_score": 80.0},
                            {"subject_name": "Operating Systems (Sample)", "completed_topics": 3, "pending_topics": 1, "progress_percent": 75.0, "avg_quiz_score": 82.5},
                        ],
                    },
                }
            )
        finally:
            conn.close()

    return app


app = create_app()

if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000"))
    debug_mode = os.getenv("FLASK_DEBUG", "False").lower() == "true"
    app.run(host="127.0.0.1", port=port, debug=debug_mode)
