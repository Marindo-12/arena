"""Rotating student QR tokens and one-time event scanning."""

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend.app.api.events import award_event_checkin
from backend.app.core.dependencies import require_student, require_teacher
from backend.app.db.database import connect

QR_TOKEN_LIFETIME_SECONDS = 45


class ScanRequest(BaseModel):
    event_id: int = Field(gt=0)
    qr_token: str = Field(min_length=1, max_length=200)


def create_qr_router(database_path: str) -> APIRouter:
    router = APIRouter(tags=["card", "scan"])

    @router.get("/card/token")
    def get_rotating_token(student_id: int = Depends(require_student)):
        token = secrets.token_urlsafe(32)
        token_digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
        issued_at = datetime.now(timezone.utc).replace(microsecond=0)
        expires_at = issued_at + timedelta(seconds=QR_TOKEN_LIFETIME_SECONDS)
        with connect(database_path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                UPDATE qr_tokens SET invalidated_at = ?
                WHERE student_id = ? AND used_at IS NULL AND invalidated_at IS NULL
                """,
                (issued_at.isoformat(), student_id),
            )
            connection.execute(
                """
                INSERT INTO qr_tokens (token_hash, student_id, issued_at, expires_at)
                VALUES (?, ?, ?, ?)
                """,
                (token_digest, student_id, issued_at.isoformat(), expires_at.isoformat()),
            )
        return {
            "qr_token": token,
            "expires_in_seconds": QR_TOKEN_LIFETIME_SECONDS,
            "expires_at": expires_at.isoformat(),
        }

    @router.post("/scan", status_code=201)
    def scan_event(
        request: ScanRequest,
        teacher_id: int = Depends(require_teacher),
    ):
        token_digest = hashlib.sha256(request.qr_token.encode("utf-8")).hexdigest()
        now = datetime.now(timezone.utc).replace(microsecond=0)
        failure: HTTPException | None = None
        result = None

        with connect(database_path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            token_row = connection.execute(
                """
                SELECT id, student_id, expires_at, used_at, invalidated_at
                FROM qr_tokens WHERE token_hash = ?
                """,
                (token_digest,),
            ).fetchone()

            if token_row is None:
                connection.execute(
                    "INSERT INTO security_logs (type, details) VALUES (?, ?)",
                    ("qr_invalid", f"event_id={request.event_id}"),
                )
                failure = HTTPException(status_code=401, detail="Invalid QR token")
            elif token_row["used_at"] is not None:
                connection.execute(
                    "INSERT INTO security_logs (type, student_id, details) VALUES (?, ?, ?)",
                    ("qr_replay", token_row["student_id"], f"event_id={request.event_id}"),
                )
                failure = HTTPException(status_code=409, detail="QR token has already been used")
            elif token_row["invalidated_at"] is not None:
                connection.execute(
                    "INSERT INTO security_logs (type, student_id, details) VALUES (?, ?, ?)",
                    ("qr_rotated", token_row["student_id"], f"event_id={request.event_id}"),
                )
                failure = HTTPException(status_code=409, detail="QR token has been rotated")
            elif datetime.fromisoformat(token_row["expires_at"]) <= now:
                connection.execute(
                    "INSERT INTO security_logs (type, student_id, details) VALUES (?, ?, ?)",
                    ("qr_expired", token_row["student_id"], f"event_id={request.event_id}"),
                )
                failure = HTTPException(status_code=409, detail="QR token has expired")
            else:
                try:
                    result = award_event_checkin(
                        connection,
                        request.event_id,
                        token_row["student_id"],
                        teacher_id,
                    )
                except HTTPException as exc:
                    connection.execute(
                        "INSERT INTO security_logs (type, student_id, details) VALUES (?, ?, ?)",
                        ("qr_checkin_rejected", token_row["student_id"], f"event_id={request.event_id}"),
                    )
                    failure = exc
                else:
                    connection.execute(
                        "UPDATE qr_tokens SET used_at = ? WHERE id = ?",
                        (now.isoformat(), token_row["id"]),
                    )

        if failure is not None:
            raise failure
        return result

    return router
