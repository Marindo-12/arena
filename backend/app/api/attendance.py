"""Professor-managed attendance records."""

import sqlite3
from datetime import datetime
from typing import Literal

import jwt
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from backend.app.core.security import decode_session_token, transaction_hash
from backend.app.db.database import connect

bearer_scheme = HTTPBearer(auto_error=False)
ATTENDANCE_POINTS_PER_CLASS = 5


class AttendanceSessionRequest(BaseModel):
    title: str = Field(min_length=1, max_length=150)
    topic: str = Field(min_length=1, max_length=100)
    starts_at: datetime | None = None


class AttendanceRecordRequest(BaseModel):
    student_id: int = Field(gt=0)
    status: Literal["present", "absent"]


def require_teacher(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> int:
    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = decode_session_token(credentials.credentials)
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired session token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    if payload.get("role") != "teacher":
        raise HTTPException(status_code=403, detail="Teacher role required")
    try:
        return int(payload["sub"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=401, detail="Invalid session token") from exc


def create_attendance_router(database_path: str) -> APIRouter:
    router = APIRouter(prefix="/attendance", tags=["attendance"])

    @router.post("/sessions", status_code=201)
    def create_session(
        request: AttendanceSessionRequest,
        teacher_id: int = Depends(require_teacher),
    ):
        title = request.title.strip()
        topic = request.topic.strip()
        if not title or not topic:
            raise HTTPException(status_code=422, detail="Title and topic cannot be blank")
        starts_at = request.starts_at.isoformat() if request.starts_at else None
        with connect(database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO attendance_sessions (title, topic, starts_at, created_by)
                VALUES (?, ?, COALESCE(?, CURRENT_TIMESTAMP), ?)
                """,
                (title, topic, starts_at, teacher_id),
            )
            session_id = cursor.lastrowid
        return {"session_id": session_id, "title": title, "topic": topic}

    @router.post("/sessions/{session_id}/records", status_code=201)
    def mark_attendance(
        session_id: int,
        request: AttendanceRecordRequest,
        teacher_id: int = Depends(require_teacher),
    ):
        with connect(database_path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            session = connection.execute(
                "SELECT id FROM attendance_sessions WHERE id = ?", (session_id,)
            ).fetchone()
            if session is None:
                raise HTTPException(status_code=404, detail="Attendance session not found")
            student = connection.execute(
                "SELECT id FROM students WHERE id = ?", (request.student_id,)
            ).fetchone()
            if student is None:
                raise HTTPException(status_code=404, detail="Student not found")

            try:
                cursor = connection.execute(
                    """
                    INSERT INTO attendance_records
                        (session_id, student_id, status, marked_by)
                    VALUES (?, ?, ?, ?)
                    """,
                    (session_id, request.student_id, request.status, teacher_id),
                )
            except sqlite3.IntegrityError as exc:
                raise HTTPException(
                    status_code=409,
                    detail="Attendance has already been recorded for this student and session",
                ) from exc

            record = connection.execute(
                """
                SELECT id, session_id, student_id, status, marked_by, marked_at
                FROM attendance_records WHERE id = ?
                """,
                (cursor.lastrowid,),
            ).fetchone()

            points_awarded = (
                ATTENDANCE_POINTS_PER_CLASS if request.status == "present" else 0
            )
            if points_awarded:
                previous = connection.execute(
                    "SELECT hash FROM transactions ORDER BY id DESC LIMIT 1"
                ).fetchone()
                prev_hash = previous["hash"] if previous else None
                source_id = str(record["id"])
                digest = transaction_hash(
                    request.student_id,
                    "attendance",
                    source_id,
                    points_awarded,
                    record["marked_at"],
                    prev_hash,
                )
                connection.execute(
                    """
                    INSERT INTO transactions
                        (student_id, source_type, source_id, points, timestamp, prev_hash, hash)
                    VALUES (?, 'attendance', ?, ?, ?, ?, ?)
                    """,
                    (
                        request.student_id,
                        source_id,
                        points_awarded,
                        record["marked_at"],
                        prev_hash,
                        digest,
                    ),
                )
        response = dict(record)
        response["points_awarded"] = points_awarded
        return response

    return router
