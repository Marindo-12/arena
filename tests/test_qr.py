import hashlib
import sqlite3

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
    teacher_token = client.post(
        "/auth/login", json={"email": "teacher@example.edu", "password": "teacher-password"}
    ).json()["access_token"]
    student_token = client.post(
        "/auth/login", json={"email": "student@example.edu", "password": "student-password"}
    ).json()["access_token"]
    return client, database_path, teacher_id, student_id, teacher_token, student_token


def create_event(client, teacher_token, points=30):
    response = client.post(
        "/events",
        headers={"Authorization": f"Bearer {teacher_token}"},
        json={"title": "Club database night", "topic": "databases", "points_value": points},
    )
    assert response.status_code == 201
    return response.json()["event_id"]


def issue_qr(client, student_token):
    return client.get("/card/token", headers={"Authorization": f"Bearer {student_token}"})


def test_rotating_qr_returns_short_lived_token_stored_only_as_hash(tmp_path):
    client, database_path, _, student_id, _, student_token = make_client(tmp_path / "unipulse.db")

    response = issue_qr(client, student_token)

    assert response.status_code == 200
    qr_token = response.json()["qr_token"]
    assert qr_token
    assert response.json()["expires_in_seconds"] == 45
    with sqlite3.connect(database_path) as connection:
        token_hash, stored_student_id, used_at = connection.execute(
            "SELECT token_hash, student_id, used_at FROM qr_tokens"
        ).fetchone()
    assert token_hash == hashlib.sha256(qr_token.encode()).hexdigest()
    assert token_hash != qr_token
    assert stored_student_id == student_id
    assert used_at is None


def test_scan_awards_event_once_and_logs_replay_attempt(tmp_path):
    client, database_path, _, student_id, teacher_token, student_token = make_client(tmp_path / "unipulse.db")
    event_id = create_event(client, teacher_token, points=45)
    qr_token = issue_qr(client, student_token).json()["qr_token"]
    payload = {"event_id": event_id, "qr_token": qr_token}
    headers = {"Authorization": f"Bearer {teacher_token}"}

    first_scan = client.post("/scan", headers=headers, json=payload)
    replay_scan = client.post("/scan", headers=headers, json=payload)

    assert first_scan.status_code == 201
    assert first_scan.json()["student_id"] == student_id
    assert first_scan.json()["points_awarded"] == 45
    assert replay_scan.status_code == 409
    assert client.get("/students/{}/balance".format(student_id)).json()["balance"] == 45
    with sqlite3.connect(database_path) as connection:
        log = connection.execute(
            "SELECT type, student_id FROM security_logs ORDER BY id DESC LIMIT 1"
        ).fetchone()
    assert log == ("qr_replay", student_id)


def test_expired_qr_token_is_rejected_and_logged(tmp_path):
    client, database_path, _, student_id, teacher_token, student_token = make_client(tmp_path / "unipulse.db")
    event_id = create_event(client, teacher_token)
    qr_token = issue_qr(client, student_token).json()["qr_token"]
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            "UPDATE qr_tokens SET expires_at = ? WHERE token_hash = ?",
            ("2000-01-01T00:00:00+00:00", hashlib.sha256(qr_token.encode()).hexdigest()),
        )

    response = client.post(
        "/scan",
        headers={"Authorization": f"Bearer {teacher_token}"},
        json={"event_id": event_id, "qr_token": qr_token},
    )

    assert response.status_code == 409
    with sqlite3.connect(database_path) as connection:
        log = connection.execute(
            "SELECT type, student_id FROM security_logs ORDER BY id DESC LIMIT 1"
        ).fetchone()
        award_count = connection.execute("SELECT COUNT(*) FROM transactions WHERE source_type = 'event'").fetchone()[0]
    assert log == ("qr_expired", student_id)
    assert award_count == 0


def test_student_cannot_scan_event_tokens(tmp_path):
    client, _, _, _, teacher_token, student_token = make_client(tmp_path / "unipulse.db")
    event_id = create_event(client, teacher_token)
    qr_token = issue_qr(client, student_token).json()["qr_token"]

    response = client.post(
        "/scan",
        headers={"Authorization": f"Bearer {student_token}"},
        json={"event_id": event_id, "qr_token": qr_token},
    )

    assert response.status_code == 403
