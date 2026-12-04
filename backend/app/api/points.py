"""Point award endpoint and hash-chained transaction log."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend.app.core.security import transaction_hash
from backend.app.core.dependencies import require_teacher_or_admin
from backend.app.db.database import connect

POINT_RANGES = {
    "quiz": (10, 30),
}
QUIZZES_PER_DAY_LIMIT = 5


class AddPointsRequest(BaseModel):
    student_id: int = Field(gt=0)
    source_type: str = Field(min_length=1, max_length=50)
    source_id: str = Field(min_length=1, max_length=100)
    points: int | None = Field(default=None, gt=0)


def create_points_router(database_path: str) -> APIRouter:
    router = APIRouter(prefix="/points", tags=["points"])

    @router.post("/add", status_code=201)
    def add_points(
        request: AddPointsRequest,
        staff_id: int = Depends(require_teacher_or_admin),
    ):
        if request.source_type not in POINT_RANGES:
            raise HTTPException(
                status_code=422,
                detail=f"Unsupported points source: {request.source_type}",
            )
        if request.source_type == "quiz":
            minimum, maximum = POINT_RANGES["quiz"]
            if request.points is None:
                raise HTTPException(status_code=422, detail="Quiz points are required")
            if not minimum <= request.points <= maximum:
                raise HTTPException(
                    status_code=422,
                    detail=f"quiz awards must be between {minimum} and {maximum} points",
                )

        with connect(database_path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            student = connection.execute(
                "SELECT id FROM students WHERE id = ?", (request.student_id,)
            ).fetchone()
            if student is None:
                raise HTTPException(status_code=404, detail="Student not found")

            duplicate = connection.execute(
                """
                SELECT id FROM transactions
                WHERE student_id = ? AND source_type = ? AND source_id = ?
                """,
                (request.student_id, request.source_type, request.source_id),
            ).fetchone()
            if duplicate is not None:
                raise HTTPException(status_code=409, detail="Points source already recorded")

            awarded_points = request.points
            if request.source_type == "quiz":
                utc_today = datetime.now(timezone.utc).date().isoformat()
                daily_count = connection.execute(
                    """
                    SELECT COUNT(*) AS count FROM transactions
                    WHERE student_id = ? AND source_type = 'quiz' AND date(timestamp) = ?
                    """,
                    (request.student_id, utc_today),
                ).fetchone()["count"]
                if daily_count >= QUIZZES_PER_DAY_LIMIT:
                    raise HTTPException(
                        status_code=429,
                        detail=f"A student may earn points from at most {QUIZZES_PER_DAY_LIMIT} quizzes per UTC day",
                    )
            previous = connection.execute(
                "SELECT hash FROM transactions ORDER BY id DESC LIMIT 1"
            ).fetchone()
            prev_hash = previous["hash"] if previous else None
            timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
            transaction_digest = transaction_hash(
                request.student_id,
                request.source_type,
                request.source_id,
                awarded_points,
                timestamp,
                prev_hash,
            )
            cursor = connection.execute(
                """
                INSERT INTO transactions
                    (student_id, source_type, source_id, points, timestamp, prev_hash, hash)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    request.student_id,
                    request.source_type,
                    request.source_id,
                    awarded_points,
                    timestamp,
                    prev_hash,
                    transaction_digest,
                ),
            )
            balance = connection.execute(
                "SELECT COALESCE(SUM(points), 0) AS balance FROM transactions WHERE student_id = ?",
                (request.student_id,),
            ).fetchone()["balance"]
            transaction_id = cursor.lastrowid

        return {
            "transaction_id": transaction_id,
            "student_id": request.student_id,
            "points": awarded_points,
            "balance": balance,
            "prev_hash": prev_hash,
            "hash": transaction_digest,
        }

    return router
