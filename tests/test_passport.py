import json
import sqlite3

from fastapi.testclient import TestClient

from backend.app.core.security import hash_password
from backend.app.main import create_app


def make_passport_client(database_path):
    client = TestClient(create_app(database_path=database_path))
    with sqlite3.connect(database_path) as connection:
        student_id = connection.execute(
            """
            INSERT INTO students (name, email, password_hash, role, faculty, year)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            ("Sara B.", "sara@example.edu", hash_password("password123"), "student", "Engineering", 2),
        ).lastrowid
        other_student_id = connection.execute(
            """
            INSERT INTO students (name, email, password_hash, role, faculty, year)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            ("Other Student", "other@example.edu", hash_password("password456"), "student", "Science", 1),
        ).lastrowid
    login = client.post(
        "/auth/login", json={"email": "sara@example.edu", "password": "password123"}
    )
    return client, database_path, student_id, other_student_id, login.json()["access_token"]


def test_student_gets_signed_passport_and_public_verification(tmp_path):
    client, database_path, student_id, _, token = make_passport_client(tmp_path / "unipulse.db")

    response = client.get(
        f"/passport/{student_id}", headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 201
    passport = response.json()
    assert passport["algorithm"] == "Ed25519"
    assert passport["payload"]["student"]["name"] == "Sara B."
    assert "email" not in json.dumps(passport["payload"])
    with sqlite3.connect(database_path) as connection:
        stored = connection.execute(
            "SELECT json_payload, signature FROM passports WHERE id = ?",
            (passport["passport_code"],),
        ).fetchone()
    assert json.loads(stored[0]) == passport["payload"]
    assert stored[1] == passport["signature"]

    verification = client.get(f"/verify/{passport['passport_code']}")

    assert verification.status_code == 200
    assert verification.json()["valid"] is True
    assert verification.json()["issuer"] == "ENSA Khouribga"


def test_modified_passport_payload_fails_public_verification(tmp_path):
    client, database_path, student_id, _, token = make_passport_client(tmp_path / "unipulse.db")
    response = client.get(
        f"/passport/{student_id}", headers={"Authorization": f"Bearer {token}"}
    )
    passport_code = response.json()["passport_code"]

    with sqlite3.connect(database_path) as connection:
        connection.execute(
            "UPDATE passports SET json_payload = ? WHERE id = ?",
            ('{"tampered":true}', passport_code),
        )

    verification = client.get(f"/verify/{passport_code}")

    assert verification.status_code == 200
    assert verification.json()["valid"] is False


def test_student_cannot_issue_another_students_passport(tmp_path):
    client, _, student_id, other_student_id, token = make_passport_client(tmp_path / "unipulse.db")

    response = client.get(
        f"/passport/{other_student_id}", headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 403


def test_unknown_passport_code_returns_not_found(tmp_path):
    client, _, _, _, _ = make_passport_client(tmp_path / "unipulse.db")

    response = client.get("/verify/9999")

    assert response.status_code == 404
