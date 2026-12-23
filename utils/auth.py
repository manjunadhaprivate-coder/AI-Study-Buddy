import hashlib
import hmac
import re
import secrets
from functools import wraps
from typing import Callable, Optional, Tuple

from flask import current_app, g, jsonify, redirect, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from database.db_init import get_connection, is_serverless_env

EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def hash_password(password: str) -> str:
    """Hash a plain-text password securely using Werkzeug."""
    return generate_password_hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """Verify a password against a stored Werkzeug password hash."""
    if not password_hash or not password:
        return False
    return check_password_hash(password_hash, password)


def make_demo_credential_digest(secret_key: str, email: str, password: str) -> str:
    """Create a keyed HMAC digest for stateless serverless demo registration continuity."""
    msg = f"{email.strip().lower()}:{password}".encode("utf-8")
    return hmac.new(secret_key.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def verify_demo_credential_digest(secret_key: str, email: str, password: str, expected_digest: str) -> bool:
    """Verify a keyed HMAC credential digest without exposing password or hash."""
    if not expected_digest:
        return False
    actual = make_demo_credential_digest(secret_key, email, password)
    return hmac.compare_digest(actual, expected_digest)


def validate_full_name(full_name: str) -> Tuple[bool, str]:
    """Validate student's full name / username."""
    cleaned = " ".join((full_name or "").strip().split())
    if len(cleaned) < 2:
        return False, "Full name must be at least 2 characters long."
    if len(cleaned) > 80:
        return False, "Full name cannot exceed 80 characters."
    if not re.match(r"^[A-Za-z0-9 ._\-']+$", cleaned):
        return False, "Full name may contain letters, numbers, spaces, dots, hyphens, and underscores."
    return True, cleaned


def validate_email(email: str) -> Tuple[bool, str]:
    """Validate and normalize email address."""
    normalized = (email or "").strip().lower()
    if not normalized:
        return False, "Email address is required."
    if len(normalized) > 150 or not EMAIL_REGEX.match(normalized):
        return False, "Please enter a valid email address."
    return True, normalized


def validate_password_strength(password: str) -> Tuple[bool, str]:
    """Enforce basic password strength rules."""
    if not password or len(password) < 8:
        return False, "Password must be at least 8 characters long."
    if len(password) > 128:
        return False, "Password cannot exceed 128 characters."
    if not re.search(r"[A-Z]", password):
        return False, "Password must include at least one uppercase letter."
    if not re.search(r"[a-z]", password):
        return False, "Password must include at least one lowercase letter."
    if not re.search(r"[0-9]", password):
        return False, "Password must include at least one number."
    return True, ""


def get_csrf_token() -> str:
    """Return the current session's CSRF token, creating one if absent."""
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token


def validate_csrf_token() -> bool:
    """Verify the request's CSRF token against the session token."""
    expected = session.get("csrf_token")
    if not expected:
        return False

    provided = request.headers.get("X-CSRFToken") or request.form.get("csrf_token")
    if not provided and request.is_json:
        payload = request.get_json(silent=True) or {}
        if isinstance(payload, dict):
            provided = payload.get("csrf_token")

    if not provided or not isinstance(provided, str):
        return False
    return hmac.compare_digest(expected, provided)


def csrf_protected(view_func: Callable) -> Callable:
    """Require valid CSRF token for state-changing requests."""

    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            if not validate_csrf_token():
                if request.path.startswith("/api/"):
                    return jsonify({"error": "Invalid or missing CSRF token. Please refresh the page."}), 403
                return jsonify({"error": "Invalid or missing CSRF token."}), 403
        return view_func(*args, **kwargs)

    return wrapped


def load_current_user() -> Optional[dict]:
    """Load the logged-in user from SQLite, with seamless serverless cold-start recovery."""
    if hasattr(g, "current_user"):
        return g.current_user

    user_id = session.get("user_id")
    if not user_id:
        g.current_user = None
        return None

    db_path = current_app.config.get("DATABASE_PATH")
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            """
            SELECT id, full_name, email, study_goal, preferred_subject, created_at, last_login_at
            FROM users
            WHERE id = ?
            """,
            (user_id,),
        ).fetchone()
        if not row:
            # In ephemeral serverless environments (/tmp), rehydrate authenticated session user
            # if this cold lambda instance hasn't seen this signed session's user row yet.
            sess_name = session.get("user_name")
            sess_email = session.get("user_email")
            if (is_serverless_env() or current_app.config.get("SERVERLESS_MODE")) and sess_name and sess_email:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO users (id, full_name, email, password_hash)
                    VALUES (?, ?, ?, '!serverless-rehydrated')
                    """,
                    (int(user_id), str(sess_name), str(sess_email).lower()),
                )
                conn.commit()
                row = conn.execute(
                    """
                    SELECT id, full_name, email, study_goal, preferred_subject, created_at, last_login_at
                    FROM users
                    WHERE id = ?
                    """,
                    (user_id,),
                ).fetchone()

        if not row:
            session.clear()
            g.current_user = None
            return None

        g.current_user = dict(row)
        return g.current_user
    finally:
        conn.close()


def login_required(view_func: Callable) -> Callable:
    """Protect pages and API endpoints from unauthenticated access."""

    @wraps(view_func)
    def wrapped(*args, **kwargs):
        user = load_current_user()
        if not user:
            if request.path.startswith("/api/"):
                return jsonify({"error": "Authentication required. Please log in."}), 401
            return redirect(url_for("login_page"))
        return view_func(*args, **kwargs)

    return wrapped


def login_user_session(user: dict, preserve_demo_reg: Optional[dict] = None) -> None:
    """Establish a clean authenticated Flask session for the user."""
    reg_ticket = preserve_demo_reg if preserve_demo_reg is not None else session.get("demo_reg_ticket")
    session.clear()
    session.permanent = True
    session["user_id"] = int(user["id"])
    session["user_name"] = str(user["full_name"])
    session["user_email"] = str(user["email"])
    session["show_welcome_popup"] = True
    session["csrf_token"] = secrets.token_urlsafe(32)
    if reg_ticket:
        session["demo_reg_ticket"] = reg_ticket


def logout_user_session() -> None:
    """Clear the authenticated user's session while preserving serverless reg continuity."""
    reg_ticket = session.get("demo_reg_ticket")
    session.clear()
    session["csrf_token"] = secrets.token_urlsafe(32)
    if reg_ticket:
        session["demo_reg_ticket"] = reg_ticket
