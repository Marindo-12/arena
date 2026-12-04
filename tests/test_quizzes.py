import sqlite3

from fastapi.testclient import TestClient

from backend.app.core.security import hash_password
from backend.app.main import create_app


def make_quiz_client(database_path):
    client = TestClient(create_app(database_path=database_path))
    with sqlite3.connect(database_path) as connection:
        teacher_id = connection.execute(
            """
            INSERT INTO students (name, email, password_hash, role, faculty, year)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            ("Teacher", "teacher@example.edu", hash_password("teacher-password"), "teacher", "Engineering", 1),
        ).lastrowid
        student_id = connection.execute(
            """
            INSERT INTO students (name, email, password_hash, role, faculty, year)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            ("Student", "student@example.edu", hash_password("student-password"), "student", "Engineering", 2),
        ).lastrowid
    teacher_token = client.post(
        "/auth/login", json={"email": "teacher@example.edu", "password": "teacher-password"}
    ).json()["access_token"]
    student_token = client.post(
        "/auth/login", json={"email": "student@example.edu", "password": "student-password"}
    ).json()["access_token"]
    return client, database_path, teacher_id, student_id, teacher_token, student_token


def create_quiz(client, teacher_token, title="Database basics"):
    questions = [
        {
            "prompt": f"Question {index}",
            "choices": ["A", "B", "C", "D"],
            "correct_answer": "A",
            "explanation": f"Explanation {index}",
        }
        for index in range(1, 6)
    ]
    return client.post(
        "/quizzes",
        headers={"Authorization": f"Bearer {teacher_token}"},
        json={"title": title, "topic": "databases", "difficulty": "easy", "questions": questions},
    )


def get_student_quiz(client, student_token, quiz_id):
    return client.get(
        f"/quizzes/{quiz_id}", headers={"Authorization": f"Bearer {student_token}"}
    )


def submit_quiz(client, student_token, quiz_id, question_ids, correct_count):
    answers = {
        str(question_id): ("A" if index < correct_count else "B")
        for index, question_id in enumerate(question_ids)
    }
    return client.post(
        f"/quizzes/{quiz_id}/submit",
        headers={"Authorization": f"Bearer {student_token}"},
        json={"answers": answers},
    )


def test_quiz_score_and_points_are_computed_from_answers(tmp_path):
    database_path = tmp_path / "unipulse.db"
    client, _, _, student_id, teacher_token, student_token = make_quiz_client(database_path)
    quiz_response = create_quiz(client, teacher_token)
    assert quiz_response.status_code == 201
    quiz_id = quiz_response.json()["quiz_id"]

    quiz = get_student_quiz(client, student_token, quiz_id)
    assert quiz.status_code == 200
    questions = quiz.json()["questions"]
    assert len(questions) == 5
    assert all("correct_answer" not in question for question in questions)

    response = submit_quiz(
        client,
        student_token,
        quiz_id,
        [question["question_id"] for question in questions],
        correct_count=4,
    )

    assert response.status_code == 201
    assert response.json()["correct_count"] == 4
    assert response.json()["score"] == 80
    assert response.json()["points_awarded"] == 26
    assert client.get(f"/students/{student_id}/balance").json()["balance"] == 26
    assert client.get("/audit/verify").json()["valid"] is True
    with sqlite3.connect(database_path) as connection:
        result = connection.execute(
            "SELECT score, correct_count, question_count FROM quiz_results"
        ).fetchone()
    assert result == (80.0, 4, 5)


def test_quiz_can_be_submitted_only_once_by_same_student(tmp_path):
    client, _, _, _, teacher_token, student_token = make_quiz_client(tmp_path / "unipulse.db")
    quiz_id = create_quiz(client, teacher_token).json()["quiz_id"]
    questions = get_student_quiz(client, student_token, quiz_id).json()["questions"]
    question_ids = [question["question_id"] for question in questions]

    first = submit_quiz(client, student_token, quiz_id, question_ids, 3)
    duplicate = submit_quiz(client, student_token, quiz_id, question_ids, 3)

    assert first.status_code == 201
    assert duplicate.status_code == 409


def test_quiz_daily_limit_is_five_completed_quizzes(tmp_path):
    client, _, _, _, teacher_token, student_token = make_quiz_client(tmp_path / "unipulse.db")
    quiz_ids = [
        create_quiz(client, teacher_token, title=f"Quiz {index}").json()["quiz_id"]
        for index in range(1, 7)
    ]

    responses = []
    for quiz_id in quiz_ids:
        questions = get_student_quiz(client, student_token, quiz_id).json()["questions"]
        responses.append(
            submit_quiz(
                client,
                student_token,
                quiz_id,
                [question["question_id"] for question in questions],
                0,
            )
        )

    assert [response.status_code for response in responses[:5]] == [201] * 5
    assert responses[5].status_code == 429


def test_student_cannot_award_quiz_points_directly(tmp_path):
    client, _, _, student_id, _, student_token = make_quiz_client(tmp_path / "unipulse.db")

    response = client.post(
        "/points/add",
        headers={"Authorization": f"Bearer {student_token}"},
        json={"student_id": student_id, "source_type": "quiz", "source_id": "fake", "points": 30},
    )

    assert response.status_code == 403


def test_student_cannot_create_quizzes(tmp_path):
    client, _, _, _, _, student_token = make_quiz_client(tmp_path / "unipulse.db")

    response = create_quiz(client, student_token)

    assert response.status_code == 403
