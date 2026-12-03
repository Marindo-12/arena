import sqlite3

from fastapi.testclient import TestClient

from backend.app.core.security import hash_password, transaction_hash
from backend.app.main import create_app


def make_audit_client(database_path):
    client = TestClient(create_app(database_path=database_path))
    with sqlite3.connect(database_path) as connection:
        student_id = connection.execute(
            """
            INSERT INTO students (name, email, password_hash, role, faculty, year)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            ("Sara B.", "sara@example.edu", hash_password("password123"), "student", "Engineering", 2),
        ).lastrowid
        first_timestamp = "2026-12-03T10:00:00+00:00"
        first_hash = transaction_hash(student_id, "quiz", "quiz-1", 20, first_timestamp, None)
        connection.execute(
            """
            INSERT INTO transactions
                (student_id, source_type, source_id, points, timestamp, prev_hash, hash)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (student_id, "quiz", "quiz-1", 20, first_timestamp, None, first_hash),
        )
        second_timestamp = "2026-12-03T10:05:00+00:00"
        second_hash = transaction_hash(
            student_id, "event", "event-1", 30, second_timestamp, first_hash
        )
        connection.execute(
            """
            INSERT INTO transactions
                (student_id, source_type, source_id, points, timestamp, prev_hash, hash)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (student_id, "event", "event-1", 30, second_timestamp, first_hash, second_hash),
        )
    return client, database_path


def test_audit_verify_accepts_valid_hash_chain(tmp_path):
    client, _ = make_audit_client(tmp_path / "unipulse.db")

    response = client.get("/audit/verify")

    assert response.status_code == 200
    assert response.json() == {
        "valid": True,
        "checked_transactions": 2,
        "broken_transaction_id": None,
    }


def test_audit_verify_reports_first_tampered_transaction(tmp_path):
    client, database_path = make_audit_client(tmp_path / "unipulse.db")
    with sqlite3.connect(database_path) as connection:
        connection.execute("UPDATE transactions SET points = 99 WHERE id = 2")

    response = client.get("/audit/verify")

    assert response.status_code == 200
    assert response.json() == {
        "valid": False,
        "checked_transactions": 2,
        "broken_transaction_id": 2,
    }
