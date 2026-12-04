"""Teacher-created quizzes and server-scored student submissions."""

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator

from backend.app.core.dependencies import require_student, require_teacher
from backend.app.core.security import transaction_hash
from backend.app.db.database import connect

QUIZ_QUESTION_COUNT = 5
QUIZ_DAILY_LIMIT = 5
QUIZ_BASE_POINTS = 10
QUIZ_POINTS_PER_CORRECT_ANSWER = 4


class QuizQuestionInput(BaseModel):
    prompt: str = Field(min_length=1, max_length=1000)
    choices: list[str] = Field(min_length=2, max_length=6)
    correct_answer: str = Field(min_length=1, max_length=500)
    explanation: str = Field(min_length=1, max_length=2000)

    @model_validator(mode="after")
    def validate_choices(self):
        normalized_choices = [choice.strip() for choice in self.choices]
        if any(not choice for choice in normalized_choices):
            raise ValueError("Choices cannot be blank")
        if len(set(normalized_choices)) != len(normalized_choices):
            raise ValueError("Choices must be unique")
        if self.correct_answer.strip() not in normalized_choices:
            raise ValueError("The correct answer must be one of the choices")
        return self


class CreateQuizRequest(BaseModel):
    title: str = Field(min_length=1, max_length=150)
    topic: str = Field(min_length=1, max_length=100)
    difficulty: str = Field(min_length=1, max_length=30)
    questions: list[QuizQuestionInput] = Field(
        min_length=QUIZ_QUESTION_COUNT, max_length=QUIZ_QUESTION_COUNT
    )


class SubmitQuizRequest(BaseModel):
    answers: dict[int, str]


def create_quizzes_router(database_path: str) -> APIRouter:
    router = APIRouter(prefix="/quizzes", tags=["quizzes"])

    @router.post("", status_code=201)
    def create_quiz(
        request: CreateQuizRequest,
        teacher_id: int = Depends(require_teacher),
    ):
        title = request.title.strip()
        topic = request.topic.strip()
        difficulty = request.difficulty.strip()
        if not title or not topic or not difficulty:
            raise HTTPException(status_code=422, detail="Quiz details cannot be blank")

        with connect(database_path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            quiz = connection.execute(
                "INSERT INTO quizzes (title, topic, difficulty, created_by) VALUES (?, ?, ?, ?)",
                (title, topic, difficulty, teacher_id),
            )
            quiz_id = quiz.lastrowid
            for position, question in enumerate(request.questions, start=1):
                connection.execute(
                    """
                    INSERT INTO quiz_questions
                        (quiz_id, position, prompt, choices_json, correct_answer, explanation)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        quiz_id,
                        position,
                        question.prompt.strip(),
                        json.dumps([choice.strip() for choice in question.choices], ensure_ascii=False),
                        question.correct_answer.strip(),
                        question.explanation.strip(),
                    ),
                )
        return {"quiz_id": quiz_id, "title": title, "topic": topic, "difficulty": difficulty}

    @router.get("/{quiz_id}")
    def get_quiz(quiz_id: int, student_id: int = Depends(require_student)):
        with connect(database_path) as connection:
            quiz = connection.execute(
                "SELECT id, title, topic, difficulty FROM quizzes WHERE id = ? AND active = 1",
                (quiz_id,),
            ).fetchone()
            if quiz is None:
                raise HTTPException(status_code=404, detail="Quiz not found")
            questions = connection.execute(
                """
                SELECT id, prompt, choices_json, position
                FROM quiz_questions WHERE quiz_id = ? ORDER BY position
                """,
                (quiz_id,),
            ).fetchall()
        return {
            "quiz_id": quiz["id"],
            "title": quiz["title"],
            "topic": quiz["topic"],
            "difficulty": quiz["difficulty"],
            "questions": [
                {
                    "question_id": row["id"],
                    "prompt": row["prompt"],
                    "choices": json.loads(row["choices_json"]),
                    "position": row["position"],
                }
                for row in questions
            ],
        }

    @router.post("/{quiz_id}/submit", status_code=201)
    def submit_quiz(
        quiz_id: int,
        request: SubmitQuizRequest,
        student_id: int = Depends(require_student),
    ):
        with connect(database_path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            quiz = connection.execute(
                "SELECT id, topic, difficulty FROM quizzes WHERE id = ? AND active = 1",
                (quiz_id,),
            ).fetchone()
            if quiz is None:
                raise HTTPException(status_code=404, detail="Quiz not found")

            questions = connection.execute(
                """
                SELECT id, choices_json, correct_answer
                FROM quiz_questions WHERE quiz_id = ? ORDER BY position
                """,
                (quiz_id,),
            ).fetchall()
            if len(questions) != QUIZ_QUESTION_COUNT:
                raise HTTPException(status_code=409, detail="Quiz is not ready for submissions")
            question_ids = {row["id"] for row in questions}
            if set(request.answers) != question_ids:
                raise HTTPException(status_code=422, detail="Submit one answer for every quiz question")

            correct_count = 0
            for question in questions:
                choices = json.loads(question["choices_json"])
                answer = request.answers[question["id"]].strip()
                if answer not in choices:
                    raise HTTPException(status_code=422, detail="Each answer must match one of the listed choices")
                if answer == question["correct_answer"]:
                    correct_count += 1

            duplicate = connection.execute(
                "SELECT id FROM quiz_results WHERE student_id = ? AND quiz_id = ?",
                (student_id, quiz_id),
            ).fetchone()
            if duplicate is not None:
                raise HTTPException(status_code=409, detail="This quiz has already been completed")

            utc_today = datetime.now(timezone.utc).date().isoformat()
            daily_count = connection.execute(
                """
                SELECT COUNT(*) AS count FROM transactions
                WHERE student_id = ? AND source_type = 'quiz' AND date(timestamp) = ?
                """,
                (student_id, utc_today),
            ).fetchone()["count"]
            if daily_count >= QUIZ_DAILY_LIMIT:
                raise HTTPException(
                    status_code=429,
                    detail=f"A student may complete at most {QUIZ_DAILY_LIMIT} rewarded quizzes per UTC day",
                )

            points_awarded = QUIZ_BASE_POINTS + correct_count * QUIZ_POINTS_PER_CORRECT_ANSWER
            score = correct_count * 100.0 / QUIZ_QUESTION_COUNT
            timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
            result = connection.execute(
                """
                INSERT INTO quiz_results
                    (student_id, topic, score, difficulty, timestamp, quiz_id, correct_count, question_count)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    student_id,
                    quiz["topic"],
                    score,
                    quiz["difficulty"],
                    timestamp,
                    quiz_id,
                    correct_count,
                    QUIZ_QUESTION_COUNT,
                ),
            )
            result_id = result.lastrowid
            source_id = str(result_id)
            previous = connection.execute(
                "SELECT hash FROM transactions ORDER BY id DESC LIMIT 1"
            ).fetchone()
            prev_hash = previous["hash"] if previous else None
            digest = transaction_hash(
                student_id, "quiz", source_id, points_awarded, timestamp, prev_hash
            )
            connection.execute(
                """
                INSERT INTO transactions
                    (student_id, source_type, source_id, points, timestamp, prev_hash, hash)
                VALUES (?, 'quiz', ?, ?, ?, ?, ?)
                """,
                (student_id, source_id, points_awarded, timestamp, prev_hash, digest),
            )
            balance = connection.execute(
                "SELECT COALESCE(SUM(points), 0) AS balance FROM transactions WHERE student_id = ?",
                (student_id,),
            ).fetchone()["balance"]

        return {
            "quiz_result_id": result_id,
            "quiz_id": quiz_id,
            "correct_count": correct_count,
            "question_count": QUIZ_QUESTION_COUNT,
            "score": score,
            "points_awarded": points_awarded,
            "balance": balance,
        }

    return router
