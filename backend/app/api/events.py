"""Teacher-managed campus and hackathon events with verified check-ins."""

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend.app.core.dependencies import require_teacher
from backend.app.core.security import transaction_hash
from backend.app.db.database import connect

EVENT_POINTS_MINIMUM = 30
EVENT_POINTS_MAXIMUM = 100


class EventCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=150)
    topic: str = Field(min_length=1, max_length=100)
    points_value: int
    event_type: Literal["club_event", "internal_hackathon", "external_hackathon"] = "club_event"
    location: str | None = Field(default=None, max_length=150)
    organizer: str | None = Field(default=None, max_length=150)
    starts_at: datetime | None = None


class EventCheckinRequest(BaseModel):
    student_id: int = Field(gt=0)


def create_events_router(database_path: str) -> APIRouter:
    router = APIRouter(prefix="/events", tags=["events"])

    @router.post("", status_code=201)
    def create_event(
        request: EventCreateRequest,
        teacher_id: int = Depends(require_teacher),
    ):
        if not EVENT_POINTS_MINIMUM <= request.points_value <= EVENT_POINTS_MAXIMUM:
            raise HTTPException(
                status_code=422,
                detail=f"Event awards must be between {EVENT_POINTS_MINIMUM} and {EVENT_POINTS_MAXIMUM} points",
            )
        title = request.title.strip()
        topic = request.topic.strip()
        if not title or not topic:
            raise HTTPException(status_code=422, detail="Event title and topic cannot be blank")
        starts_at = request.starts_at.isoformat() if request.starts_at else None
        with connect(database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO events
                    (title, date, points_value, location, organizer, topic, event_type, created_by)
                VALUES (?, COALESCE(?, CURRENT_TIMESTAMP), ?, ?, ?, ?, ?, ?)
                """,
                (
                    title,
                    starts_at,
                    request.points_value,
                    request.location.strip() if request.location else None,
                    request.organizer.strip() if request.organizer else None,
                    topic,
                    request.event_type,
                    teacher_id,
                ),
            )
            event_id = cursor.lastrowid
        return {
            "event_id": event_id,
            "title": title,
            "topic": topic,
            "event_type": request.event_type,
            "points_value": request.points_value,
        }

    @router.post("/{event_id}/check-ins", status_code=201)
    def check_in_student(
        event_id: int,
        request: EventCheckinRequest,
        teacher_id: int = Depends(require_teacher),
    ):
        with connect(database_path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            event = connection.execute(
                "SELECT id, points_value, topic FROM events WHERE id = ?", (event_id,)
            ).fetchone()
            if event is None:
                raise HTTPException(status_code=404, detail="Event not found")
            student = connection.execute(
                "SELECT id FROM students WHERE id = ?", (request.student_id,)
            ).fetchone()
            if student is None:
                raise HTTPException(status_code=404, detail="Student not found")

            duplicate = connection.execute(
                "SELECT id FROM event_checkins WHERE event_id = ? AND student_id = ?",
                (event_id, request.student_id),
            ).fetchone()
            if duplicate is not None:
                raise HTTPException(status_code=409, detail="Student already checked in to this event")

            topic = event["topic"].strip().casefold()
            points = event["points_value"]
            if not topic or not EVENT_POINTS_MINIMUM <= points <= EVENT_POINTS_MAXIMUM:
                raise HTTPException(status_code=422, detail="Event topic or points configuration is invalid")

            week_key = datetime.now(timezone.utc).strftime("%Y-%W")
            weekly_award = connection.execute(
                """
                SELECT 1
                FROM event_checkins AS checkins
                JOIN events AS previous_events ON previous_events.id = checkins.event_id
                WHERE checkins.student_id = ?
                  AND lower(trim(previous_events.topic)) = ?
                  AND strftime('%Y-%W', checkins.checked_at) = ?
                LIMIT 1
                """,
                (request.student_id, topic, week_key),
            ).fetchone()
            if weekly_award is not None:
                raise HTTPException(
                    status_code=409,
                    detail="An event for this topic has already been awarded this UTC week",
                )

            checked_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            checkin = connection.execute(
                """
                INSERT INTO event_checkins (event_id, student_id, checked_by, checked_at)
                VALUES (?, ?, ?, ?)
                """,
                (event_id, request.student_id, teacher_id, checked_at),
            )
            checkin_id = checkin.lastrowid
            previous = connection.execute(
                "SELECT hash FROM transactions ORDER BY id DESC LIMIT 1"
            ).fetchone()
            prev_hash = previous["hash"] if previous else None
            source_id = str(checkin_id)
            digest = transaction_hash(
                request.student_id,
                "event",
                source_id,
                points,
                checked_at,
                prev_hash,
            )
            connection.execute(
                """
                INSERT INTO transactions
                    (student_id, source_type, source_id, points, timestamp, prev_hash, hash)
                VALUES (?, 'event', ?, ?, ?, ?, ?)
                """,
                (request.student_id, source_id, points, checked_at, prev_hash, digest),
            )

        return {
            "checkin_id": checkin_id,
            "event_id": event_id,
            "student_id": request.student_id,
            "checked_by": teacher_id,
            "checked_at": checked_at,
            "points_awarded": points,
            "hash": digest,
        }

    return router
