import sqlite3

import pytest
from fastapi.testclient import TestClient

from backend.app.core.security import hash_password
from backend.app.main import create_app


def make_client(database_path):
    client = TestClient(create_app(database_path=database_path))
    with sqlite3.connect(database_path) as connection:
        teacher_id = connection.execute(
            """
            INSERT INTO students (name, email, password_hash, role, faculty, year)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            ("Teacher One", "teacher@example.edu", hash_password("teacher-password"), "teacher", "Engineering", 1),
        ).lastrowid
        student_id = connection.execute(
            """
            INSERT INTO students (name, email, password_hash, role, faculty, year)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            ("Student One", "student@example.edu", hash_password("student-password"), "student", "Engineering", 2),
        ).lastrowid
    teacher_login = client.post(
        "/auth/login", json={"email": "teacher@example.edu", "password": "teacher-password"}
    )
    student_login = client.post(
        "/auth/login", json={"email": "student@example.edu", "password": "student-password"}
    )
    return client, teacher_id, student_id, teacher_login.json()["access_token"], student_login.json()["access_token"]


def issue_certificate(client, token, student_id, code="CERT-001", points=50):
    return client.post(
        "/certifications/issue",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "student_id": student_id,
            "title": "Data Analysis Foundations",
            "certification_type": "course",
            "issuer": "ENSA Khouribga",
            "certificate_code": code,
            "points": points,
        },
    )


def test_teacher_issues_certificate_and_awards_selected_points(tmp_path):
    database_path = tmp_path / "unipulse.db"
    client, teacher_id, student_id, teacher_token, _ = make_client(database_path)

    response = issue_certificate(client, teacher_token, student_id, points=60)

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "issued"
    assert body["points_awarded"] == 60
    assert body["issued_by"] == teacher_id
    balance = client.get(f"/students/{student_id}/balance").json()
    assert balance["balance"] == 60
    assert balance["history"][0]["source_type"] == "certification"
    with sqlite3.connect(database_path) as connection:
        certificate = connection.execute(
            "SELECT certification_type, issuer, points_awarded FROM certifications"
        ).fetchone()
    assert certificate == ("course", "ENSA Khouribga", 60)


def test_student_cannot_issue_certificates(tmp_path):
    client, _, student_id, _, student_token = make_client(tmp_path / "unipulse.db")

    response = issue_certificate(client, student_token, student_id)

    assert response.status_code == 403


@pytest.mark.parametrize("points", [9, 101])
def test_certificate_points_must_be_between_10_and_100(tmp_path, points):
    client, _, student_id, teacher_token, _ = make_client(tmp_path / "unipulse.db")

    response = issue_certificate(client, teacher_token, student_id, points=points)

    assert response.status_code == 422


def test_same_certificate_code_cannot_be_awarded_twice(tmp_path):
    database_path = tmp_path / "unipulse.db"
    client, _, student_id, teacher_token, _ = make_client(database_path)

    first = issue_certificate(client, teacher_token, student_id, code="CERT-001", points=50)
    duplicate = issue_certificate(client, teacher_token, student_id, code="CERT-001", points=50)

    assert first.status_code == 201
    assert duplicate.status_code == 409
    with sqlite3.connect(database_path) as connection:
        count = connection.execute("SELECT COUNT(*) FROM certifications").fetchone()[0]
    assert count == 1
