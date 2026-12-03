import sqlite3

from fastapi.testclient import TestClient

from backend.app.core.security import hash_password
from backend.app.db.database import initialize_database
from backend.app.main import create_app


def test_database_initializes_required_schema(tmp_path):
    database_path = tmp_path / "unipulse.db"

    initialize_database(database_path)

    with sqlite3.connect(database_path) as connection:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }

    assert {
        "students",
        "events",
        "transactions",
        "quiz_results",
        "rewards",
        "redemptions",
        "nfc_tags",
        "passports",
        "security_logs",
    } <= tables


def test_login_returns_session_token_and_role_for_valid_credentials(tmp_path):
    database_path = tmp_path / "unipulse.db"
    initialize_database(database_path)

    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            INSERT INTO students (name, email, password_hash, role, faculty, year)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                "Sara B.",
                "sara@example.edu",
                hash_password("correct horse battery staple"),
                "student",
                "Engineering",
                2,
            ),
        )

    client = TestClient(create_app(database_path=database_path))
    response = client.post(
        "/auth/login",
        json={"email": "sara@example.edu", "password": "correct horse battery staple"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["access_token"]
    assert body["token_type"] == "bearer"
    assert body["role"] == "student"


def test_login_rejects_incorrect_password(tmp_path):
    database_path = tmp_path / "unipulse.db"
    initialize_database(database_path)

    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            INSERT INTO students (name, email, password_hash, role, faculty, year)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                "Sara B.",
                "sara@example.edu",
                hash_password("correct horse battery staple"),
                "student",
                "Engineering",
                2,
            ),
        )

    client = TestClient(create_app(database_path=database_path))
    response = client.post(
        "/auth/login",
        json={"email": "sara@example.edu", "password": "wrong password"},
    )

    assert response.status_code == 401
