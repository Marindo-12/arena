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


def create_event(client, token, title="Database club talk", topic="databases", points=30, event_type="club_event"):
    return client.post(
        "/events",
        headers={"Authorization": f"Bearer {token}"},
        json={"title": title, "topic": topic, "points_value": points, "event_type": event_type},
    )


def check_in(client, token, event_id, student_id):
    return client.post(
        f"/events/{event_id}/check-ins",
        headers={"Authorization": f"Bearer {token}"},
        json={"student_id": student_id},
    )


def test_teacher_creates_event_and_verified_checkin_awards_configured_points(tmp_path):
    database_path = tmp_path / "unipulse.db"
    client, teacher_id, student_id, teacher_token, _ = make_client(database_path)

    event_response = create_event(client, teacher_token, points=45, event_type="internal_hackathon")
    assert event_response.status_code == 201
    checkin_response = check_in(client, teacher_token, event_response.json()["event_id"], student_id)

    assert checkin_response.status_code == 201
    assert checkin_response.json()["points_awarded"] == 45
    assert checkin_response.json()["checked_by"] == teacher_id
    balance = client.get(f"/students/{student_id}/balance").json()
    assert balance["balance"] == 45
    assert balance["history"][0]["source_type"] == "event"
    with sqlite3.connect(database_path) as connection:
        checkin = connection.execute(
            "SELECT event_id, student_id, checked_by FROM event_checkins"
        ).fetchone()
    assert checkin == (event_response.json()["event_id"], student_id, teacher_id)


def test_student_cannot_create_or_verify_event_attendance(tmp_path):
    client, _, student_id, _, student_token = make_client(tmp_path / "unipulse.db")

    event_response = create_event(client, student_token)

    assert event_response.status_code == 403
    teacher_token = client.post(
        "/auth/login", json={"email": "teacher@example.edu", "password": "teacher-password"}
    ).json()["access_token"]
    event_response = create_event(client, teacher_token)
    checkin_response = check_in(client, student_token, event_response.json()["event_id"], student_id)
    assert checkin_response.status_code == 403


@pytest.mark.parametrize("points", [29, 101])
def test_event_points_must_be_between_30_and_100(tmp_path, points):
    client, _, _, teacher_token, _ = make_client(tmp_path / "unipulse.db")

    response = create_event(client, teacher_token, points=points)

    assert response.status_code == 422


def test_student_cannot_receive_two_event_awards_for_same_topic_in_one_week(tmp_path):
    client, _, student_id, teacher_token, _ = make_client(tmp_path / "unipulse.db")
    first = create_event(client, teacher_token, title="Database lecture", points=30)
    second = create_event(client, teacher_token, title="Database hackathon", points=80, event_type="external_hackathon")

    first_checkin = check_in(client, teacher_token, first.json()["event_id"], student_id)
    second_checkin = check_in(client, teacher_token, second.json()["event_id"], student_id)

    assert first_checkin.status_code == 201
    assert second_checkin.status_code == 409


def test_duplicate_event_checkin_is_rejected(tmp_path):
    client, _, student_id, teacher_token, _ = make_client(tmp_path / "unipulse.db")
    event = create_event(client, teacher_token)

    first = check_in(client, teacher_token, event.json()["event_id"], student_id)
    duplicate = check_in(client, teacher_token, event.json()["event_id"], student_id)

    assert first.status_code == 201
    assert duplicate.status_code == 409
