import sqlite3

from fastapi.testclient import TestClient

from backend.app.core.security import hash_password
from backend.app.main import create_app


def make_client(database_path):
    client = TestClient(create_app(database_path=database_path))
    with sqlite3.connect(database_path) as connection:
        student_id = connection.execute(
            """
            INSERT INTO students (name, email, password_hash, role, faculty, year)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            ("Student One", "student@example.edu", hash_password("student-password"), "student", "Engineering", 2),
        ).lastrowid
        teacher_id = connection.execute(
            """
            INSERT INTO students (name, email, password_hash, role, faculty, year)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            ("Teacher One", "teacher@example.edu", hash_password("teacher-password"), "teacher", "Engineering", 1),
        ).lastrowid
    student_login = client.post(
        "/auth/login", json={"email": "student@example.edu", "password": "student-password"}
    )
    teacher_login = client.post(
        "/auth/login", json={"email": "teacher@example.edu", "password": "teacher-password"}
    )
    return (
        client,
        student_id,
        teacher_id,
        student_login.json()["access_token"],
        teacher_login.json()["access_token"],
    )


def submit_external_certificate(client, token, credential_id="COURsera-123"):
    return client.post(
        "/certifications/external-submissions",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "title": "Python Data Analysis",
            "certificate_type": "course_completion",
            "issuer": "Coursera",
            "credential_id": credential_id,
            "credential_url": "https://coursera.org/verify/COURsera-123",
        },
    )


def test_student_submits_external_certificate_for_analysis(tmp_path):
    database_path = tmp_path / "unipulse.db"
    client, student_id, _, student_token, _ = make_client(database_path)

    response = submit_external_certificate(client, student_token)

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "pending_analysis"
    assert body["points_awarded"] == 0
    with sqlite3.connect(database_path) as connection:
        row = connection.execute(
            """
            SELECT student_id, title, certificate_type, issuer, credential_id, ai_status
            FROM external_cert_submissions
            """
        ).fetchone()
    assert row == (
        student_id,
        "Python Data Analysis",
        "course_completion",
        "Coursera",
        "COURsera-123",
        "pending",
    )


def test_teacher_cannot_submit_certificate_as_a_student(tmp_path):
    client, _, _, _, teacher_token = make_client(tmp_path / "unipulse.db")

    response = submit_external_certificate(client, teacher_token)

    assert response.status_code == 403


def test_duplicate_external_certificate_is_rejected(tmp_path):
    database_path = tmp_path / "unipulse.db"
    client, _, _, student_token, _ = make_client(database_path)

    first = submit_external_certificate(client, student_token)
    duplicate = submit_external_certificate(client, student_token)

    assert first.status_code == 201
    assert duplicate.status_code == 409
    with sqlite3.connect(database_path) as connection:
        count = connection.execute("SELECT COUNT(*) FROM external_cert_submissions").fetchone()[0]
    assert count == 1
