import sqlite3

import pytest
from fastapi.testclient import TestClient

from backend.app.core.security import hash_password, transaction_hash
from backend.app.main import create_app


def make_reward_client(database_path, initial_balance=100, stock=2, active=1, role="student"):
    client = TestClient(create_app(database_path=database_path))
    with sqlite3.connect(database_path) as connection:
        student_id = connection.execute(
            """
            INSERT INTO students (name, email, password_hash, role, faculty, year)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            ("Sara B.", "sara@example.edu", hash_password("password123"), role, "Engineering", 2),
        ).lastrowid
        reward_id = connection.execute(
            "INSERT INTO rewards (title, cost, stock, active) VALUES (?, ?, ?, ?)",
            ("Print credit", 80, stock, active),
        ).lastrowid
        if initial_balance:
            timestamp = "2026-12-04T10:00:00+00:00"
            digest = transaction_hash(student_id, "quiz", "quiz-seed", initial_balance, timestamp, None)
            connection.execute(
                """
                INSERT INTO transactions
                    (student_id, source_type, source_id, points, timestamp, prev_hash, hash)
                VALUES (?, 'quiz', 'quiz-seed', ?, ?, NULL, ?)
                """,
                (student_id, initial_balance, timestamp, digest),
            )
    login = client.post(
        "/auth/login", json={"email": "sara@example.edu", "password": "password123"}
    )
    return client, database_path, student_id, reward_id, login.json()["access_token"]


def test_redeem_reward_deducts_points_and_stock_atomically(tmp_path):
    client, database_path, student_id, reward_id, token = make_reward_client(tmp_path / "unipulse.db")

    response = client.post(
        "/rewards/redeem",
        headers={"Authorization": f"Bearer {token}"},
        json={"reward_id": reward_id},
    )

    assert response.status_code == 201
    assert response.json()["points_spent"] == 80
    assert response.json()["balance"] == 20
    with sqlite3.connect(database_path) as connection:
        stock = connection.execute("SELECT stock FROM rewards WHERE id = ?", (reward_id,)).fetchone()[0]
        redemption = connection.execute(
            "SELECT student_id, reward_id, status FROM redemptions"
        ).fetchone()
    assert stock == 1
    assert redemption == (student_id, reward_id, "completed")
    assert client.get("/audit/verify").json()["valid"] is True


def test_reward_cannot_be_redeemed_without_enough_points(tmp_path):
    client, database_path, _, reward_id, token = make_reward_client(
        tmp_path / "unipulse.db", initial_balance=50
    )

    response = client.post(
        "/rewards/redeem",
        headers={"Authorization": f"Bearer {token}"},
        json={"reward_id": reward_id},
    )

    assert response.status_code == 409
    with sqlite3.connect(database_path) as connection:
        stock = connection.execute("SELECT stock FROM rewards WHERE id = ?", (reward_id,)).fetchone()[0]
        redemption_count = connection.execute("SELECT COUNT(*) FROM redemptions").fetchone()[0]
    assert stock == 2
    assert redemption_count == 0


@pytest.mark.parametrize("stock,active", [(0, 1), (2, 0)])
def test_unavailable_reward_cannot_be_redeemed(tmp_path, stock, active):
    client, database_path, _, reward_id, token = make_reward_client(
        tmp_path / "unipulse.db", stock=stock, active=active
    )

    response = client.post(
        "/rewards/redeem",
        headers={"Authorization": f"Bearer {token}"},
        json={"reward_id": reward_id},
    )

    assert response.status_code == 409
    with sqlite3.connect(database_path) as connection:
        count = connection.execute("SELECT COUNT(*) FROM redemptions").fetchone()[0]
    assert count == 0


def test_teacher_cannot_redeem_student_rewards(tmp_path):
    client, _, _, reward_id, token = make_reward_client(
        tmp_path / "unipulse.db", role="teacher"
    )

    response = client.post(
        "/rewards/redeem",
        headers={"Authorization": f"Bearer {token}"},
        json={"reward_id": reward_id},
    )

    assert response.status_code == 403
