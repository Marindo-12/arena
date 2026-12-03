import sqlite3

from fastapi.testclient import TestClient

from backend.app.core.security import hash_password
from backend.app.main import create_app


def make_client_with_student(tmp_path):
    database_path = tmp_path / "unipulse.db"
    client = TestClient(create_app(database_path=database_path))
    with sqlite3.connect(database_path) as connection:
        cursor = connection.execute(
            """
            INSERT INTO students (name, email, password_hash, role, faculty, year)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            ("Sara B.", "sara@example.edu", hash_password("password123"), "student", "Engineering", 2),
        )
        student_id = cursor.lastrowid
    return client, database_path, student_id


def test_add_points_records_sha256_hash_chain(tmp_path):
    client, database_path, student_id = make_client_with_student(tmp_path)

    first_response = client.post(
        "/points/add",
        json={"student_id": student_id, "source_type": "quiz", "source_id": "quiz-1", "points": 20},
    )
    second_response = client.post(
        "/points/add",
        json={"student_id": student_id, "source_type": "event", "source_id": "event-1", "points": 30},
    )

    assert first_response.status_code == 201
    assert second_response.status_code == 201
    first = first_response.json()
    second = second_response.json()
    assert first["points"] == 20
    assert first["prev_hash"] is None
    assert len(first["hash"]) == 64
    assert second["points"] == 30
    assert second["prev_hash"] == first["hash"]
    assert len(second["hash"]) == 64

    with sqlite3.connect(database_path) as connection:
        rows = connection.execute(
            "SELECT points, prev_hash, hash FROM transactions WHERE student_id = ? ORDER BY id",
            (student_id,),
        ).fetchall()
    assert rows == [(20, None, first["hash"]), (30, first["hash"], second["hash"])]


def test_add_points_rejects_duplicate_source(tmp_path):
    client, _, student_id = make_client_with_student(tmp_path)
    payload = {
        "student_id": student_id,
        "source_type": "quiz",
        "source_id": "quiz-1",
        "points": 20,
    }

    first_response = client.post("/points/add", json=payload)
    duplicate_response = client.post("/points/add", json=payload)

    assert first_response.status_code == 201
    assert duplicate_response.status_code == 409

import pytest


@pytest.mark.parametrize("points", [9, 31])
def test_quiz_points_must_be_between_10_and_30(tmp_path, points):
    client, database_path, student_id = make_client_with_student(tmp_path)

    response = client.post(
        "/points/add",
        json={
            "student_id": student_id,
            "source_type": "quiz",
            "source_id": "quiz-out-of-range",
            "points": points,
        },
    )

    assert response.status_code == 422
    with sqlite3.connect(database_path) as connection:
        count = connection.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    assert count == 0


def test_sixth_quiz_award_in_one_day_is_rejected(tmp_path):
    client, database_path, student_id = make_client_with_student(tmp_path)

    for quiz_number in range(1, 6):
        response = client.post(
            "/points/add",
            json={
                "student_id": student_id,
                "source_type": "quiz",
                "source_id": f"quiz-{quiz_number}",
                "points": 10,
            },
        )
        assert response.status_code == 201

    response = client.post(
        "/points/add",
        json={
            "student_id": student_id,
            "source_type": "quiz",
            "source_id": "quiz-6",
            "points": 10,
        },
    )

    assert response.status_code == 429
    with sqlite3.connect(database_path) as connection:
        count = connection.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    assert count == 5


@pytest.mark.parametrize("points", [29, 101])
def test_event_points_must_be_between_30_and_100(tmp_path, points):
    client, database_path, student_id = make_client_with_student(tmp_path)

    response = client.post(
        "/points/add",
        json={
            "student_id": student_id,
            "source_type": "event",
            "source_id": "event-out-of-range",
            "points": points,
        },
    )

    assert response.status_code == 422
    with sqlite3.connect(database_path) as connection:
        count = connection.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    assert count == 0


def test_unknown_points_source_is_rejected(tmp_path):
    client, database_path, student_id = make_client_with_student(tmp_path)

    response = client.post(
        "/points/add",
        json={
            "student_id": student_id,
            "source_type": "mystery-activity",
            "source_id": "activity-1",
            "points": 500,
        },
    )

    assert response.status_code == 422
    with sqlite3.connect(database_path) as connection:
        count = connection.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    assert count == 0
