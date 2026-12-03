import sqlite3

from fastapi.testclient import TestClient

from backend.app.core.security import hash_password
from backend.app.main import create_app


def test_balance_returns_points_and_transaction_history(tmp_path):
    database_path = tmp_path / "unipulse.db"
    client = TestClient(create_app(database_path=database_path))

    with sqlite3.connect(database_path) as connection:
        cursor = connection.execute(
            """
            INSERT INTO students (name, email, password_hash, role, faculty, year)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            ("Sara B.", "sara@example.edu", hash_password("password123"), "student", "Engineering", 2),
        )
        student_id = cursor.lastrowid
        connection.execute(
            """
            INSERT INTO transactions
                (student_id, source_type, source_id, points, prev_hash, hash)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (student_id, "quiz", "quiz-1", 20, "", "hash-1"),
        )
        connection.execute(
            """
            INSERT INTO transactions
                (student_id, source_type, source_id, points, prev_hash, hash)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (student_id, "event", "event-1", 30, "hash-1", "hash-2"),
        )

    response = client.get(f"/students/{student_id}/balance")

    assert response.status_code == 200
    body = response.json()
    assert body["student_id"] == student_id
    assert body["balance"] == 50
    assert [item["points"] for item in body["history"]] == [30, 20]
    assert [item["source_type"] for item in body["history"]] == ["event", "quiz"]
