import sqlite3
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from backend.app.core.security import hash_password
from backend.app.main import create_app


def create_account(connection, name, email, role):
    return connection.execute(
        """
        INSERT INTO students (name, email, password_hash, role, faculty, year)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (name, email, hash_password("password123"), role, "Engineering", 2),
    ).lastrowid


def make_analytics_client(database_path):
    client = TestClient(create_app(database_path=database_path))
    with sqlite3.connect(database_path) as connection:
        admin_id = create_account(connection, "Admin", "admin@example.edu", "admin")
        teacher_id = create_account(connection, "Teacher", "teacher@example.edu", "teacher")
        active_student_id = create_account(connection, "Active", "active@example.edu", "student")
        quiet_student_id = create_account(connection, "Quiet", "quiet@example.edu", "student")
        timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        connection.execute(
            """
            INSERT INTO transactions
                (student_id, source_type, source_id, points, timestamp, prev_hash, hash)
            VALUES (?, 'quiz', 'quiz-1', 100, ?, NULL, 'hash-1')
            """,
            (active_student_id, timestamp),
        )
        connection.execute(
            """
            INSERT INTO transactions
                (student_id, source_type, source_id, points, timestamp, prev_hash, hash)
            VALUES (?, 'redemption', 'redemption-1', -80, ?, 'hash-1', 'hash-2')
            """,
            (active_student_id, timestamp),
        )
        connection.execute(
            """
            INSERT INTO transactions
                (student_id, source_type, source_id, points, timestamp, prev_hash, hash)
            VALUES (?, 'event', 'checkin-1', 30, ?, 'hash-2', 'hash-3')
            """,
            (active_student_id, timestamp),
        )
        event_id = connection.execute(
            "INSERT INTO events (title, topic, points_value) VALUES (?, ?, ?)",
            ("Club meetup", "databases", 30),
        ).lastrowid
        connection.execute(
            "INSERT INTO event_checkins (event_id, student_id, checked_by) VALUES (?, ?, ?)",
            (event_id, active_student_id, teacher_id),
        )

    tokens = {}
    for role, email in [
        ("admin", "admin@example.edu"),
        ("teacher", "teacher@example.edu"),
        ("student", "active@example.edu"),
    ]:
        response = client.post("/auth/login", json={"email": email, "password": "password123"})
        tokens[role] = response.json()["access_token"]
    return client, tokens, active_student_id, quiet_student_id


def test_teacher_and_admin_get_aggregate_analytics(tmp_path):
    client, tokens, _, _ = make_analytics_client(tmp_path / "unipulse.db")

    for role in ("admin", "teacher"):
        response = client.get(
            "/admin/analytics",
            headers={"Authorization": f"Bearer {tokens[role]}"},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["total_students"] == 2
        assert data["active_students_30d"] == 1
        assert data["points_awarded_total"] == 130
        assert data["points_redeemed_total"] == 80
        assert data["event_checkins_total"] == 1
        assert data["points_by_source"] == {"event": 30, "quiz": 100}
        assert data["points_distribution"] == {"0-99": 2, "100-499": 0, "500+": 0}


def test_student_cannot_read_admin_analytics(tmp_path):
    client, tokens, _, _ = make_analytics_client(tmp_path / "unipulse.db")

    response = client.get(
        "/admin/analytics",
        headers={"Authorization": f"Bearer {tokens['student']}"},
    )

    assert response.status_code == 403


def test_analytics_requires_authentication(tmp_path):
    client, _, _, _ = make_analytics_client(tmp_path / "unipulse.db")

    response = client.get("/admin/analytics")

    assert response.status_code == 401
