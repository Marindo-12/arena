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


def submit_project(client, student_token, title="Study planner"):
    return client.post(
        "/projects/submissions",
        headers={"Authorization": f"Bearer {student_token}"},
        json={
            "title": title,
            "description": "A project built to practise databases.",
            "repository_url": "https://github.com/student/study-planner",
        },
    )


def test_teacher_approval_awards_project_points_to_submitter(tmp_path):
    client, teacher_id, student_id = create_demo_client(tmp_path / "unipulse.db")
    student_token = login_token(client, "student@example.edu", "student-password")
    teacher_token = login_token(client, "teacher@example.edu", "teacher-password")

    submission = submit_project(client, student_token)
    assert submission.status_code == 201
    submission_id = submission.json()["submission_id"]
    assert submission.json()["status"] == "pending"

    approval = client.post(
        f"/projects/submissions/{submission_id}/approve",
        headers={"Authorization": f"Bearer {teacher_token}"},
        json={"points": 100},
    )

    assert approval.status_code == 200
    assert approval.json()["status"] == "approved"
    assert approval.json()["points_awarded"] == 100
    assert approval.json()["reviewed_by"] == teacher_id
    balance = client.get(f"/students/{student_id}/balance").json()
    assert balance["balance"] == 100
    assert balance["history"][0]["source_type"] == "project"


def test_student_cannot_approve_project_submission(tmp_path):
    client, _, _ = create_demo_client(tmp_path / "unipulse.db")
    student_token = login_token(client, "student@example.edu", "student-password")
    submission = submit_project(client, student_token)
    assert submission.status_code == 201

    response = client.post(
        f"/projects/submissions/{submission.json()['submission_id']}/approve",
        headers={"Authorization": f"Bearer {student_token}"},
        json={"points": 100},
    )

    assert response.status_code == 403


def test_project_award_must_be_within_80_to_150_points(tmp_path):
    client, student_token_id, _ = create_demo_client(tmp_path / "unipulse.db")
    student_token = login_token(client, "student@example.edu", "student-password")
    teacher_token = login_token(client, "teacher@example.edu", "teacher-password")
    submission = submit_project(client, student_token)
    assert submission.status_code == 201

    response = client.post(
        f"/projects/submissions/{submission.json()['submission_id']}/approve",
        headers={"Authorization": f"Bearer {teacher_token}"},
        json={"points": 151},
    )

    assert response.status_code == 422
    with sqlite3.connect(tmp_path / "unipulse.db") as connection:
        count = connection.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    assert count == 0


def test_second_project_award_in_same_utc_week_is_rejected(tmp_path):
    client, _, _ = create_demo_client(tmp_path / "unipulse.db")
    student_token = login_token(client, "student@example.edu", "student-password")
    teacher_token = login_token(client, "teacher@example.edu", "teacher-password")
    first = submit_project(client, student_token, "Project one")
    second = submit_project(client, student_token, "Project two")
    headers = {"Authorization": f"Bearer {teacher_token}"}

    first_approval = client.post(
        f"/projects/submissions/{first.json()['submission_id']}/approve",
        headers=headers,
        json={"points": 80},
    )
    second_approval = client.post(
        f"/projects/submissions/{second.json()['submission_id']}/approve",
        headers=headers,
        json={"points": 80},
    )

    assert first_approval.status_code == 200
    assert second_approval.status_code == 409


def test_teacher_can_reject_project_without_awarding_points(tmp_path):
    client, _, student_id = create_demo_client(tmp_path / "unipulse.db")
    student_token = login_token(client, "student@example.edu", "student-password")
    teacher_token = login_token(client, "teacher@example.edu", "teacher-password")
    submission = submit_project(client, student_token)
    assert submission.status_code == 201

    rejection = client.post(
        f"/projects/submissions/{submission.json()['submission_id']}/reject",
        headers={"Authorization": f"Bearer {teacher_token}"},
        json={"reason": "Please add a working demo."},
    )

    assert rejection.status_code == 200
    assert rejection.json()["status"] == "rejected"
    assert client.get(f"/students/{student_id}/balance").json()["balance"] == 0
