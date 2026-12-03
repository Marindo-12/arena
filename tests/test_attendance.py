import sqlite3

from fastapi.testclient import TestClient

from backend.app.core.security import hash_password
from backend.app.main import create_app


def create_demo_client(database_path):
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
    return client, teacher_id, student_id


def login_token(client, email, password):
    response = client.post("/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200
    return response.json()["access_token"]


def test_teacher_can_create_session_and_mark_attendance(tmp_path):
    database_path = tmp_path / "unipulse.db"
    client, teacher_id, student_id = create_demo_client(database_path)
    teacher_token = login_token(client, "teacher@example.edu", "teacher-password")
    headers = {"Authorization": f"Bearer {teacher_token}"}

    session_response = client.post(
        "/attendance/sessions",
        headers=headers,
        json={"title": "Database lecture", "topic": "databases"},
    )
    assert session_response.status_code == 201
    session_id = session_response.json()["session_id"]

    mark_response = client.post(
        f"/attendance/sessions/{session_id}/records",
        headers=headers,
        json={"student_id": student_id, "status": "present"},
    )

    assert mark_response.status_code == 201
    body = mark_response.json()
    assert body["session_id"] == session_id
    assert body["student_id"] == student_id
    assert body["status"] == "present"
    assert body["marked_by"] == teacher_id
    assert body["marked_at"]
    assert body["points_awarded"] == 5

    with sqlite3.connect(database_path) as connection:
        record = connection.execute(
            "SELECT status, marked_by FROM attendance_records WHERE session_id = ? AND student_id = ?",
            (session_id, student_id),
        ).fetchone()
    assert record == ("present", teacher_id)

    balance_response = client.get(f"/students/{student_id}/balance")
    assert balance_response.status_code == 200
    assert balance_response.json()["balance"] == 5
    assert balance_response.json()["history"][0]["source_type"] == "attendance"


def test_absent_student_receives_no_attendance_points(tmp_path):
    database_path = tmp_path / "unipulse.db"
    client, _, student_id = create_demo_client(database_path)
    teacher_token = login_token(client, "teacher@example.edu", "teacher-password")
    headers = {"Authorization": f"Bearer {teacher_token}"}
    session_response = client.post(
        "/attendance/sessions",
        headers=headers,
        json={"title": "Database lecture", "topic": "databases"},
    )

    mark_response = client.post(
        f"/attendance/sessions/{session_response.json()['session_id']}/records",
        headers=headers,
        json={"student_id": student_id, "status": "absent"},
    )

    assert mark_response.status_code == 201
    assert mark_response.json()["points_awarded"] == 0
    balance_response = client.get(f"/students/{student_id}/balance")
    assert balance_response.json()["balance"] == 0


def test_student_cannot_mark_attendance(tmp_path):
    database_path = tmp_path / "unipulse.db"
    client, _, student_id = create_demo_client(database_path)
    teacher_token = login_token(client, "teacher@example.edu", "teacher-password")
    session_response = client.post(
        "/attendance/sessions",
        headers={"Authorization": f"Bearer {teacher_token}"},
        json={"title": "Database lecture", "topic": "databases"},
    )
    assert session_response.status_code == 201

    student_token = login_token(client, "student@example.edu", "student-password")
    mark_response = client.post(
        f"/attendance/sessions/{session_response.json()['session_id']}/records",
        headers={"Authorization": f"Bearer {student_token}"},
        json={"student_id": student_id, "status": "present"},
    )

    assert mark_response.status_code == 403


def test_student_can_only_be_marked_once_per_session(tmp_path):
    database_path = tmp_path / "unipulse.db"
    client, _, student_id = create_demo_client(database_path)
    teacher_token = login_token(client, "teacher@example.edu", "teacher-password")
    headers = {"Authorization": f"Bearer {teacher_token}"}
    session_response = client.post(
        "/attendance/sessions",
        headers=headers,
        json={"title": "Database lecture", "topic": "databases"},
    )
    session_id = session_response.json()["session_id"]
    payload = {"student_id": student_id, "status": "present"}

    first_response = client.post(
        f"/attendance/sessions/{session_id}/records", headers=headers, json=payload
    )
    duplicate_response = client.post(
        f"/attendance/sessions/{session_id}/records", headers=headers, json=payload
    )

    assert first_response.status_code == 201
    assert duplicate_response.status_code == 409
