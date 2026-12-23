import os
import sqlite3
import tempfile
from pathlib import Path
from typing import Optional

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "database" / "database.db"


def is_serverless_env() -> bool:
    """Detect read-only or ephemeral serverless environments (such as Vercel)."""
    if (
        os.getenv("VERCEL")
        or os.getenv("VERCEL_ENV")
        or os.getenv("AWS_LAMBDA_FUNCTION_NAME")
        or os.getenv("SERVERLESS_MODE", "").lower() == "true"
    ):
        return True
    try:
        return not os.access(BASE_DIR, os.W_OK)
    except OSError:
        return True


def get_temp_storage_dir() -> Path:
    """Return a writable temporary workspace directory (e.g., /tmp/ai_study_buddy on Vercel)."""
    temp_dir = Path(tempfile.gettempdir()) / "ai_study_buddy"
    temp_dir.mkdir(parents=True, exist_ok=True)
    return temp_dir


def get_default_upload_folder() -> str:
    """Resolve upload directory, automatically using /tmp in serverless environments."""
    configured = (os.getenv("UPLOAD_FOLDER") or "").strip()
    if configured:
        return configured
    if is_serverless_env():
        return str(get_temp_storage_dir() / "uploads")
    return str(BASE_DIR / "uploads")


def get_db_path(db_path: Optional[str] = None) -> str:
    """Resolve the SQLite database path, using /tmp automatically on serverless hosts."""
    if db_path:
        return str(db_path)
    configured = (os.getenv("DATABASE_PATH") or "").strip()
    if configured:
        return configured
    if is_serverless_env():
        return str(get_temp_storage_dir() / "database.db")
    return str(DEFAULT_DB_PATH)


def get_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    """Create a SQLite connection with foreign keys and dict-like row access enabled."""
    resolved = get_db_path(db_path)
    os.makedirs(os.path.dirname(resolved), exist_ok=True)
    conn = sqlite3.connect(resolved, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def _migrate_schema(conn: sqlite3.Connection) -> None:
    """Apply additive, non-destructive migrations to preserve all existing records."""
    user_cols = {row["name"] for row in conn.execute("PRAGMA table_info(users)").fetchall()}
    if "study_goal" not in user_cols:
        conn.execute("ALTER TABLE users ADD COLUMN study_goal TEXT NOT NULL DEFAULT ''")
    if "preferred_subject" not in user_cols:
        conn.execute("ALTER TABLE users ADD COLUMN preferred_subject TEXT NOT NULL DEFAULT ''")

    mcq_cols = {row["name"] for row in conn.execute("PRAGMA table_info(mcq_questions)").fetchall()}
    if "topic_label" not in mcq_cols:
        conn.execute("ALTER TABLE mcq_questions ADD COLUMN topic_label TEXT NOT NULL DEFAULT ''")


def init_db(db_path: Optional[str] = None) -> str:
    """Initialize SQLite tables and indexes safely without altering existing data."""
    resolved = get_db_path(db_path)
    conn = get_connection(resolved)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                study_goal TEXT NOT NULL DEFAULT '',
                preferred_subject TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
                last_login_at TEXT
            );

            CREATE TABLE IF NOT EXISTS subjects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
                UNIQUE(user_id, name),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS uploaded_documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                subject_id INTEGER,
                subject_name TEXT NOT NULL DEFAULT 'General',
                original_filename TEXT NOT NULL,
                stored_filename TEXT NOT NULL,
                file_size INTEGER NOT NULL DEFAULT 0,
                page_count INTEGER NOT NULL DEFAULT 0,
                extracted_text TEXT NOT NULL,
                source_type TEXT NOT NULL DEFAULT 'pdf',
                created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS study_notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                subject_id INTEGER,
                document_id INTEGER,
                subject_name TEXT NOT NULL DEFAULT 'General',
                title TEXT NOT NULL,
                source_excerpt TEXT NOT NULL DEFAULT '',
                summary_markdown TEXT NOT NULL,
                key_concepts_json TEXT NOT NULL DEFAULT '[]',
                generation_mode TEXT NOT NULL DEFAULT 'local',
                provider_label TEXT NOT NULL DEFAULT 'Local Study Engine',
                created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE SET NULL,
                FOREIGN KEY (document_id) REFERENCES uploaded_documents(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS generated_questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                subject_id INTEGER,
                document_id INTEGER,
                subject_name TEXT NOT NULL DEFAULT 'General',
                unit_name TEXT NOT NULL DEFAULT 'Unit 1',
                question_text TEXT NOT NULL,
                answer_text TEXT NOT NULL,
                marks INTEGER NOT NULL DEFAULT 2,
                generation_mode TEXT NOT NULL DEFAULT 'local',
                provider_label TEXT NOT NULL DEFAULT 'Local Study Engine',
                created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE SET NULL,
                FOREIGN KEY (document_id) REFERENCES uploaded_documents(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS mcq_questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                quiz_session_id TEXT NOT NULL,
                subject_name TEXT NOT NULL DEFAULT 'General',
                topic_label TEXT NOT NULL DEFAULT '',
                question_text TEXT NOT NULL,
                options_json TEXT NOT NULL,
                correct_answer TEXT NOT NULL,
                explanation TEXT NOT NULL DEFAULT '',
                generation_mode TEXT NOT NULL DEFAULT 'local',
                created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS quiz_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                subject_id INTEGER,
                quiz_session_id TEXT NOT NULL,
                subject_name TEXT NOT NULL DEFAULT 'General',
                total_questions INTEGER NOT NULL,
                correct_count INTEGER NOT NULL,
                score_percent REAL NOT NULL,
                answers_json TEXT NOT NULL DEFAULT '[]',
                generation_mode TEXT NOT NULL DEFAULT 'local',
                completed_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS learning_activities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                activity_type TEXT NOT NULL,
                title TEXT NOT NULL,
                details TEXT NOT NULL DEFAULT '',
                subject_name TEXT NOT NULL DEFAULT 'General',
                created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS student_progress (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                subject_id INTEGER,
                subject_name TEXT NOT NULL,
                total_topics INTEGER NOT NULL DEFAULT 0,
                completed_topics INTEGER NOT NULL DEFAULT 0,
                pending_topics INTEGER NOT NULL DEFAULT 0,
                progress_percent REAL NOT NULL DEFAULT 0.0,
                quizzes_taken INTEGER NOT NULL DEFAULT 0,
                avg_quiz_score REAL NOT NULL DEFAULT 0.0,
                updated_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
                UNIQUE(user_id, subject_name),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE SET NULL
            );

            CREATE INDEX IF NOT EXISTS idx_subjects_user ON subjects(user_id);
            CREATE INDEX IF NOT EXISTS idx_docs_user ON uploaded_documents(user_id);
            CREATE INDEX IF NOT EXISTS idx_notes_user ON study_notes(user_id);
            CREATE INDEX IF NOT EXISTS idx_questions_user ON generated_questions(user_id);
            CREATE INDEX IF NOT EXISTS idx_mcq_user_session ON mcq_questions(user_id, quiz_session_id);
            CREATE INDEX IF NOT EXISTS idx_quiz_results_user ON quiz_results(user_id);
            CREATE INDEX IF NOT EXISTS idx_activities_user ON learning_activities(user_id);
            CREATE INDEX IF NOT EXISTS idx_progress_user ON student_progress(user_id);
            """
        )
        _migrate_schema(conn)
        conn.commit()
    finally:
        conn.close()
    return resolved


def normalize_subject_name(subject_name: Optional[str]) -> str:
    """Clean and normalize a subject name with a sensible fallback."""
    cleaned = " ".join((subject_name or "").strip().split())
    return cleaned[:80] if cleaned else "General"


def get_or_create_subject(conn: sqlite3.Connection, user_id: int, subject_name: Optional[str]) -> tuple[int, str]:
    """Return existing subject (id, name) for user_id or insert a new one."""
    name = normalize_subject_name(subject_name)
    row = conn.execute(
        "SELECT id, name FROM subjects WHERE user_id = ? AND LOWER(name) = LOWER(?)",
        (user_id, name),
    ).fetchone()
    if row:
        return int(row["id"]), str(row["name"])

    cursor = conn.execute(
        "INSERT INTO subjects (user_id, name) VALUES (?, ?)",
        (user_id, name),
    )
    return int(cursor.lastrowid), name


def log_activity(
    conn: sqlite3.Connection,
    user_id: int,
    activity_type: str,
    title: str,
    details: str = "",
    subject_name: Optional[str] = "General",
) -> None:
    """Record a learning activity for a specific student."""
    conn.execute(
        """
        INSERT INTO learning_activities (user_id, activity_type, title, details, subject_name)
        VALUES (?, ?, ?, ?, ?)
        """,
        (user_id, activity_type, title[:160], details[:400], normalize_subject_name(subject_name)),
    )


def sync_student_progress(conn: sqlite3.Connection, user_id: int) -> None:
    """Recompute and synchronize real per-subject metrics in student_progress for user_id."""
    subject_rows = conn.execute(
        "SELECT id, name FROM subjects WHERE user_id = ? ORDER BY name ASC",
        (user_id,),
    ).fetchall()

    known_subjects: dict[str, Optional[int]] = {row["name"]: int(row["id"]) for row in subject_rows}

    for extra_table in ("uploaded_documents", "study_notes", "generated_questions", "quiz_results"):
        extra_rows = conn.execute(
            f"SELECT DISTINCT subject_name FROM {extra_table} WHERE user_id = ?",
            (user_id,),
        ).fetchall()
        for extra_row in extra_rows:
            sname = extra_row["subject_name"]
            if sname not in known_subjects:
                sid, canonical = get_or_create_subject(conn, user_id, sname)
                known_subjects[canonical] = sid

    conn.execute("DELETE FROM student_progress WHERE user_id = ?", (user_id,))

    for subject_name, subject_id in known_subjects.items():
        docs_count = int(
            conn.execute(
                "SELECT COUNT(*) FROM uploaded_documents WHERE user_id = ? AND LOWER(subject_name) = LOWER(?)",
                (user_id, subject_name),
            ).fetchone()[0]
            or 0
        )
        notes_count = int(
            conn.execute(
                "SELECT COUNT(*) FROM study_notes WHERE user_id = ? AND LOWER(subject_name) = LOWER(?)",
                (user_id, subject_name),
            ).fetchone()[0]
            or 0
        )
        q2m_count = int(
            conn.execute(
                "SELECT COUNT(*) FROM generated_questions WHERE user_id = ? AND LOWER(subject_name) = LOWER(?)",
                (user_id, subject_name),
            ).fetchone()[0]
            or 0
        )

        quiz_stats = conn.execute(
            """
            SELECT
                COUNT(*) AS quizzes_taken,
                COALESCE(AVG(score_percent), 0.0) AS avg_quiz_score
            FROM quiz_results
            WHERE user_id = ? AND LOWER(subject_name) = LOWER(?)
            """,
            (user_id, subject_name),
        ).fetchone()

        quizzes_taken = int(quiz_stats["quizzes_taken"] or 0)
        avg_quiz_score = round(float(quiz_stats["avg_quiz_score"] or 0.0), 1)

        total_items = docs_count + notes_count + q2m_count + quizzes_taken
        # Honest progress metric: average quiz score when quizzes exist; otherwise milestone readiness
        if quizzes_taken > 0:
            progress_percent = avg_quiz_score
        else:
            milestones = sum(1 for c in (docs_count, notes_count, q2m_count) if c > 0)
            progress_percent = round((milestones / 4.0) * 100.0, 1) if milestones > 0 else 0.0

        conn.execute(
            """
            INSERT INTO student_progress (
                user_id, subject_id, subject_name,
                total_topics, completed_topics, pending_topics,
                progress_percent, quizzes_taken, avg_quiz_score, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            """,
            (
                user_id,
                subject_id,
                subject_name,
                total_items,
                notes_count + quizzes_taken,
                max(docs_count - notes_count, 0),
                progress_percent,
                quizzes_taken,
                avg_quiz_score,
            ),
        )


if __name__ == "__main__":
    db_file = init_db()
    print(f"SQLite database initialized at: {db_file}")
