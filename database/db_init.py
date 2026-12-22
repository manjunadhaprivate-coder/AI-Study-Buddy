import os
import sqlite3
from pathlib import Path
from typing import Optional

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "database" / "database.db"


def get_db_path(db_path: Optional[str] = None) -> str:
    """Resolve the SQLite database path."""
    if db_path:
        return str(db_path)
    return os.getenv("DATABASE_PATH", str(DEFAULT_DB_PATH))


def get_connection(db_path: Optional[str] = None) -> sqlite3.Connection:
    """Create a SQLite connection with foreign keys and dict-like row access enabled."""
    resolved = get_db_path(db_path)
    os.makedirs(os.path.dirname(resolved), exist_ok=True)
    conn = sqlite3.connect(resolved, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: Optional[str] = None) -> str:
    """Initialize all SQLite tables and indexes if they do not exist."""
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
                generation_mode TEXT NOT NULL DEFAULT 'demo',
                provider_label TEXT NOT NULL DEFAULT 'DEMO MODE',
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
                generation_mode TEXT NOT NULL DEFAULT 'demo',
                provider_label TEXT NOT NULL DEFAULT 'DEMO MODE',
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
                question_text TEXT NOT NULL,
                options_json TEXT NOT NULL,
                correct_answer TEXT NOT NULL,
                explanation TEXT NOT NULL DEFAULT '',
                generation_mode TEXT NOT NULL DEFAULT 'demo',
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
                generation_mode TEXT NOT NULL DEFAULT 'demo',
                completed_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS revision_checklist (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                subject_id INTEGER,
                subject_name TEXT NOT NULL DEFAULT 'General',
                unit_name TEXT NOT NULL DEFAULT 'General Topics',
                topic_title TEXT NOT NULL,
                is_completed INTEGER NOT NULL DEFAULT 0,
                source_type TEXT NOT NULL DEFAULT 'manual',
                generation_mode TEXT NOT NULL DEFAULT 'demo',
                created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
                updated_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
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
            CREATE INDEX IF NOT EXISTS idx_checklist_user ON revision_checklist(user_id);
            CREATE INDEX IF NOT EXISTS idx_activities_user ON learning_activities(user_id);
            CREATE INDEX IF NOT EXISTS idx_progress_user ON student_progress(user_id);
            """
        )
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
    """Recompute and synchronize student_progress per subject for the given user."""
    subject_rows = conn.execute(
        "SELECT id, name FROM subjects WHERE user_id = ? ORDER BY name ASC",
        (user_id,),
    ).fetchall()

    # Include any subject names present in checklist or quiz_results just in case
    known_subjects: dict[str, Optional[int]] = {row["name"]: int(row["id"]) for row in subject_rows}

    checklist_subjects = conn.execute(
        "SELECT DISTINCT subject_name FROM revision_checklist WHERE user_id = ?",
        (user_id,),
    ).fetchall()
    quiz_subjects = conn.execute(
        "SELECT DISTINCT subject_name FROM quiz_results WHERE user_id = ?",
        (user_id,),
    ).fetchall()

    for extra_row in list(checklist_subjects) + list(quiz_subjects):
        sname = extra_row["subject_name"]
        if sname not in known_subjects:
            sid, canonical = get_or_create_subject(conn, user_id, sname)
            known_subjects[canonical] = sid

    conn.execute("DELETE FROM student_progress WHERE user_id = ?", (user_id,))

    for subject_name, subject_id in known_subjects.items():
        stats = conn.execute(
            """
            SELECT
                COUNT(*) AS total_topics,
                COALESCE(SUM(CASE WHEN is_completed = 1 THEN 1 ELSE 0 END), 0) AS completed_topics
            FROM revision_checklist
            WHERE user_id = ? AND LOWER(subject_name) = LOWER(?)
            """,
            (user_id, subject_name),
        ).fetchone()

        total_topics = int(stats["total_topics"] or 0)
        completed_topics = int(stats["completed_topics"] or 0)
        pending_topics = max(total_topics - completed_topics, 0)
        progress_percent = round((completed_topics / total_topics) * 100, 1) if total_topics > 0 else 0.0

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
                total_topics,
                completed_topics,
                pending_topics,
                progress_percent,
                quizzes_taken,
                avg_quiz_score,
            ),
        )


if __name__ == "__main__":
    db_file = init_db()
    print(f"SQLite database initialized at: {db_file}")
