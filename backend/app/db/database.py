"""SQLite schema and connection helpers for the UniPulse demo."""

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS students (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('student', 'teacher', 'admin')),
    faculty TEXT,
    year INTEGER,
    consent_flags TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    date TEXT,
    points_value INTEGER NOT NULL DEFAULT 0,
    location TEXT,
    organizer TEXT,
    topic TEXT NOT NULL DEFAULT 'general',
    event_type TEXT NOT NULL DEFAULT 'club_event'
        CHECK (event_type IN ('club_event', 'internal_hackathon', 'external_hackathon')),
    created_by INTEGER REFERENCES students(id)
);
CREATE TABLE IF NOT EXISTS event_checkins (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id INTEGER NOT NULL REFERENCES events(id),
    student_id INTEGER NOT NULL REFERENCES students(id),
    checked_by INTEGER NOT NULL REFERENCES students(id),
    checked_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (event_id, student_id)
);
CREATE TABLE IF NOT EXISTS qr_tokens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    token_hash TEXT NOT NULL UNIQUE,
    student_id INTEGER NOT NULL REFERENCES students(id),
    issued_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at TEXT,
    invalidated_at TEXT
);
CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(id),
    source_type TEXT NOT NULL,
    source_id TEXT,
    points INTEGER NOT NULL,
    timestamp TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    prev_hash TEXT,
    hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS quizzes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    topic TEXT NOT NULL,
    difficulty TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    created_by INTEGER NOT NULL REFERENCES students(id),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS quiz_questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    quiz_id INTEGER NOT NULL REFERENCES quizzes(id),
    position INTEGER NOT NULL,
    prompt TEXT NOT NULL,
    choices_json TEXT NOT NULL,
    correct_answer TEXT NOT NULL,
    explanation TEXT NOT NULL,
    UNIQUE (quiz_id, position)
);
CREATE TABLE IF NOT EXISTS quiz_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(id),
    topic TEXT NOT NULL,
    score REAL NOT NULL,
    difficulty TEXT,
    timestamp TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    quiz_id INTEGER REFERENCES quizzes(id),
    correct_count INTEGER,
    question_count INTEGER
);
CREATE TABLE IF NOT EXISTS rewards (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    cost INTEGER NOT NULL,
    stock INTEGER,
    active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS redemptions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(id),
    reward_id INTEGER NOT NULL REFERENCES rewards(id),
    timestamp TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    status TEXT NOT NULL DEFAULT 'pending'
);
CREATE TABLE IF NOT EXISTS nfc_tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tag_uid_hash TEXT NOT NULL UNIQUE,
    student_id INTEGER NOT NULL REFERENCES students(id),
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS passports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(id),
    json_payload TEXT NOT NULL,
    signature TEXT NOT NULL,
    issued_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS security_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    type TEXT NOT NULL,
    student_id INTEGER REFERENCES students(id),
    details TEXT,
    timestamp TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS attendance_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    topic TEXT NOT NULL,
    starts_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    created_by INTEGER NOT NULL REFERENCES students(id),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS attendance_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL REFERENCES attendance_sessions(id),
    student_id INTEGER NOT NULL REFERENCES students(id),
    status TEXT NOT NULL CHECK (status IN ('present', 'absent')),
    marked_by INTEGER NOT NULL REFERENCES students(id),
    marked_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (session_id, student_id)
);
CREATE TABLE IF NOT EXISTS project_submissions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(id),
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    repository_url TEXT,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'approved', 'rejected')),
    points_awarded INTEGER,
    reviewed_by INTEGER REFERENCES students(id),
    review_reason TEXT,
    submitted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    reviewed_at TEXT,
    transaction_id INTEGER REFERENCES transactions(id)
);
CREATE TABLE IF NOT EXISTS certifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(id),
    title TEXT NOT NULL,
    certification_type TEXT NOT NULL,
    issuer TEXT NOT NULL,
    certificate_code TEXT,
    points_awarded INTEGER NOT NULL,
    issued_by INTEGER NOT NULL REFERENCES students(id),
    issued_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    transaction_id INTEGER REFERENCES transactions(id),
    UNIQUE (student_id, issuer, certificate_code)
);
CREATE TABLE IF NOT EXISTS external_cert_submissions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(id),
    title TEXT NOT NULL,
    certificate_type TEXT NOT NULL,
    issuer TEXT NOT NULL,
    credential_id TEXT,
    credential_url TEXT,
    status TEXT NOT NULL DEFAULT 'pending_analysis'
        CHECK (status IN ('pending_analysis', 'pending_teacher', 'awarded', 'rejected')),
    ai_status TEXT NOT NULL DEFAULT 'pending'
        CHECK (ai_status IN ('pending', 'complete', 'failed')),
    ai_recommended_points INTEGER,
    ai_summary TEXT,
    submitted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    analyzed_at TEXT,
    reviewed_by INTEGER REFERENCES students(id),
    reviewed_at TEXT,
    transaction_id INTEGER REFERENCES transactions(id),
    UNIQUE (student_id, issuer, credential_id)
);
"""


def initialize_database(database_path: str | Path) -> None:
    """Create the demo schema at ``database_path`` if it does not exist."""
    path = Path(database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript(SCHEMA)
        event_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(events)")
        }
        if "topic" not in event_columns:
            connection.execute(
                "ALTER TABLE events ADD COLUMN topic TEXT NOT NULL DEFAULT 'general'"
            )
        if "event_type" not in event_columns:
            connection.execute(
                "ALTER TABLE events ADD COLUMN event_type TEXT NOT NULL DEFAULT 'club_event'"
            )
        if "created_by" not in event_columns:
            connection.execute(
                "ALTER TABLE events ADD COLUMN created_by INTEGER REFERENCES students(id)"
            )
        quiz_result_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(quiz_results)")
        }
        if "quiz_id" not in quiz_result_columns:
            connection.execute("ALTER TABLE quiz_results ADD COLUMN quiz_id INTEGER REFERENCES quizzes(id)")
        if "correct_count" not in quiz_result_columns:
            connection.execute("ALTER TABLE quiz_results ADD COLUMN correct_count INTEGER")
        if "question_count" not in quiz_result_columns:
            connection.execute("ALTER TABLE quiz_results ADD COLUMN question_count INTEGER")
        connection.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_quiz_results_student_quiz
            ON quiz_results(student_id, quiz_id) WHERE quiz_id IS NOT NULL
            """
        )


def connect(database_path: str | Path) -> sqlite3.Connection:
    connection = sqlite3.connect(database_path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection
