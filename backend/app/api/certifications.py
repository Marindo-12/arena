"""Teacher-issued certificates with points recorded in the audit ledger."""

import sqlite3
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend.app.core.dependencies import require_student, require_teacher
from backend.app.core.security import transaction_hash
from backend.app.db.database import connect

CERTIFICATE_POINTS_MINIMUM = 10
CERTIFICATE_POINTS_MAXIMUM = 100


class IssueCertificationRequest(BaseModel):
    student_id: int = Field(gt=0)
    title: str = Field(min_length=1, max_length=150)
    certification_type: str = Field(min_length=1, max_length=50)
    issuer: str = Field(min_length=1, max_length=150)
    certificate_code: str | None = Field(default=None, max_length=100)
    points: int


class ExternalCertificationSubmissionRequest(BaseModel):
    title: str = Field(min_length=1, max_length=150)
    certificate_type: str = Field(min_length=1, max_length=50)
    issuer: str = Field(min_length=1, max_length=150)
    credential_id: str | None = Field(default=None, max_length=150)
    credential_url: str | None = Field(default=None, max_length=2048)


def create_certifications_router(database_path: str) -> APIRouter:
    router = APIRouter(prefix="/certifications", tags=["certifications"])

    @router.post("/external-submissions", status_code=201)
    def submit_external_certificate(
        request: ExternalCertificationSubmissionRequest,
        student_id: int = Depends(require_student),
    ):
        title = request.title.strip()
        certificate_type = request.certificate_type.strip()
        issuer = request.issuer.strip()
        credential_id = request.credential_id.strip() if request.credential_id else None
        credential_url = request.credential_url.strip() if request.credential_url else None
        if not title or not certificate_type or not issuer:
            raise HTTPException(status_code=422, detail="Certificate details cannot be blank")
        if credential_id == "":
            credential_id = None
        if credential_url == "":
            credential_url = None

        with connect(database_path) as connection:
            try:
                cursor = connection.execute(
                    """
                    INSERT INTO external_cert_submissions
                        (student_id, title, certificate_type, issuer, credential_id, credential_url)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (student_id, title, certificate_type, issuer, credential_id, credential_url),
                )
            except sqlite3.IntegrityError as exc:
                raise HTTPException(
                    status_code=409,
                    detail="This external certificate was already submitted",
                ) from exc

        return {
            "submission_id": cursor.lastrowid,
            "status": "pending_analysis",
            "ai_status": "pending",
            "points_awarded": 0,
        }

    @router.post("/issue", status_code=201)
    def issue_certification(
        request: IssueCertificationRequest,
        teacher_id: int = Depends(require_teacher),
    ):
        if not CERTIFICATE_POINTS_MINIMUM <= request.points <= CERTIFICATE_POINTS_MAXIMUM:
            raise HTTPException(
                status_code=422,
                detail=f"Certification awards must be between {CERTIFICATE_POINTS_MINIMUM} and {CERTIFICATE_POINTS_MAXIMUM} points",
            )

        title = request.title.strip()
        certification_type = request.certification_type.strip()
        issuer = request.issuer.strip()
        certificate_code = request.certificate_code.strip() if request.certificate_code else None
        if not title or not certification_type or not issuer:
            raise HTTPException(status_code=422, detail="Certification details cannot be blank")
        if certificate_code == "":
            certificate_code = None

        with connect(database_path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            student = connection.execute(
                "SELECT id FROM students WHERE id = ?", (request.student_id,)
            ).fetchone()
            if student is None:
                raise HTTPException(status_code=404, detail="Student not found")

            try:
                certificate = connection.execute(
                    """
                    INSERT INTO certifications
                        (student_id, title, certification_type, issuer, certificate_code,
                         points_awarded, issued_by)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        request.student_id,
                        title,
                        certification_type,
                        issuer,
                        certificate_code,
                        request.points,
                        teacher_id,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise HTTPException(
                    status_code=409,
                    detail="This certificate has already been issued to the student",
                ) from exc

            certification_id = certificate.lastrowid
            previous = connection.execute(
                "SELECT hash FROM transactions ORDER BY id DESC LIMIT 1"
            ).fetchone()
            prev_hash = previous["hash"] if previous else None
            issued_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            source_id = str(certification_id)
            digest = transaction_hash(
                request.student_id,
                "certification",
                source_id,
                request.points,
                issued_at,
                prev_hash,
            )
            transaction = connection.execute(
                """
                INSERT INTO transactions
                    (student_id, source_type, source_id, points, timestamp, prev_hash, hash)
                VALUES (?, 'certification', ?, ?, ?, ?, ?)
                """,
                (request.student_id, source_id, request.points, issued_at, prev_hash, digest),
            )
            connection.execute(
                "UPDATE certifications SET transaction_id = ?, issued_at = ? WHERE id = ?",
                (transaction.lastrowid, issued_at, certification_id),
            )

        return {
            "certification_id": certification_id,
            "status": "issued",
            "points_awarded": request.points,
            "issued_by": teacher_id,
        }

    return router
