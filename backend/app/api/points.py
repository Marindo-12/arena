"""Point award endpoint and hash-chained transaction log."""

import hashlib
import json
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.app.db.database import connect

POINT_RANGES = {
    "quiz": (10, 30),
}
QUIZZES_PER_DAY_LIMIT = 5


def _transaction_hash(
    student_id: int,
    source_type: str,
    source_id: str,
    points: int,
    timestamp: str,
    prev_hash: str | None,
) -> str:
    record = {
        "student_id": student_id,
        "source_type": source_type,
        "source_id": source_id,
        "points": points,
        "timestamp": timestamp,
        "prev_hash": prev_hash,
    }
    canonical_record = json.dumps(record, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical_record.encode("utf-8")).hexdigest()


class AddPointsRequest(BaseModel):
    student_id: int = Field(gt=0)
    source_type: str = Field(min_length=1, max_length=50)
    source_id: str = Field(min_length=1, max_length=100)
    points: int | None = Field(default=None, gt=0)


def create_points_router(database_path: str) -> APIRouter:
    router = APIRouter(prefix="/points", tags=["points"])

    @router.post("/add", status_code=201)
    def add_points(request: AddPointsRequest):
        if request.source_type not in {"quiz", "event"}:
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
            else:
                try:
                    event_id = int(request.source_id)
                except ValueError as exc:
                    raise HTTPException(status_code=422, detail="Event source_id must be an event ID") from exc

                event = connection.execute(
                    "SELECT id, points_value, topic FROM events WHERE id = ?",
                    (event_id,),
                ).fetchone()
                if event is None:
                    raise HTTPException(status_code=404, detail="Event not found")

                awarded_points = event["points_value"]
                topic = event["topic"].strip().casefold()
                if not 30 <= awarded_points <= 100:
                    raise HTTPException(
                        status_code=422,
                        detail="Configured event awards must be between 30 and 100 points",
                    )
                if not topic or (request.points is not None and request.points != awarded_points):
                    raise HTTPException(status_code=422, detail="Event points and topic configuration are invalid")

                week_key = datetime.now(timezone.utc).strftime("%Y-%W")
                already_awarded = connection.execute(
                    """
                    SELECT 1
                    FROM transactions AS transactions
                    JOIN events AS events
                      ON CAST(events.id AS TEXT) = transactions.source_id
                    WHERE transactions.student_id = ?
                      AND transactions.source_type = 'event'
                      AND lower(trim(events.topic)) = ?
                      AND strftime('%Y-%W', transactions.timestamp) = ?
                    LIMIT 1
                    """,
                    (request.student_id, topic, week_key),
                ).fetchone()
                if already_awarded is not None:
                    raise HTTPException(
                        status_code=409,
                        detail="An event for this topic has already been awarded this UTC week",
                    )

            previous = connection.execute(
                "SELECT hash FROM transactions ORDER BY id DESC LIMIT 1"
            ).fetchone()
            prev_hash = previous["hash"] if previous else None
            timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
            transaction_hash = _transaction_hash(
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
                    transaction_hash,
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
            "hash": transaction_hash,
        }

    return router
