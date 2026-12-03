"""Student project submissions with teacher review and points awards."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend.app.core.dependencies import require_student, require_teacher
from backend.app.core.security import transaction_hash
from backend.app.db.database import connect

PROJECT_POINT_MINIMUM = 80
PROJECT_POINT_MAXIMUM = 150


class ProjectSubmissionRequest(BaseModel):
    title: str = Field(min_length=1, max_length=150)
    description: str = Field(min_length=1, max_length=4000)
    repository_url: str | None = Field(default=None, max_length=2048)


class ProjectApprovalRequest(BaseModel):
    points: int


class ProjectRejectionRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=1000)


def create_projects_router(database_path: str) -> APIRouter:
    router = APIRouter(prefix="/projects", tags=["projects"])

    @router.post("/submissions", status_code=201)
    def submit_project(
        request: ProjectSubmissionRequest,
        student_id: int = Depends(require_student),
    ):
        title = request.title.strip()
        description = request.description.strip()
        if not title or not description:
            raise HTTPException(status_code=422, detail="Project title and description cannot be blank")

        with connect(database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO project_submissions
                    (student_id, title, description, repository_url)
                VALUES (?, ?, ?, ?)
                """,
                (student_id, title, description, request.repository_url),
            )
            submission_id = cursor.lastrowid
        return {"submission_id": submission_id, "status": "pending"}

    @router.post("/submissions/{submission_id}/approve")
    def approve_project(
        submission_id: int,
        request: ProjectApprovalRequest,
        teacher_id: int = Depends(require_teacher),
    ):
        if not PROJECT_POINT_MINIMUM <= request.points <= PROJECT_POINT_MAXIMUM:
            raise HTTPException(
                status_code=422,
                detail=f"Project awards must be between {PROJECT_POINT_MINIMUM} and {PROJECT_POINT_MAXIMUM} points",
            )

        with connect(database_path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            submission = connection.execute(
                "SELECT id, student_id, status FROM project_submissions WHERE id = ?",
                (submission_id,),
            ).fetchone()
            if submission is None:
                raise HTTPException(status_code=404, detail="Project submission not found")
            if submission["status"] != "pending":
                raise HTTPException(status_code=409, detail="Project submission has already been reviewed")

            week_key = datetime.now(timezone.utc).strftime("%Y-%W")
            weekly_award = connection.execute(
                """
                SELECT 1 FROM transactions
                WHERE student_id = ? AND source_type = 'project'
                  AND strftime('%Y-%W', timestamp) = ?
                LIMIT 1
                """,
                (submission["student_id"], week_key),
            ).fetchone()
            if weekly_award is not None:
                raise HTTPException(
                    status_code=409,
                    detail="A project award has already been recorded for this student this UTC week",
                )

            previous = connection.execute(
                "SELECT hash FROM transactions ORDER BY id DESC LIMIT 1"
            ).fetchone()
            prev_hash = previous["hash"] if previous else None
            timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
            source_id = str(submission_id)
            digest = transaction_hash(
                submission["student_id"],
                "project",
                source_id,
                request.points,
                timestamp,
                prev_hash,
            )
            transaction = connection.execute(
                """
                INSERT INTO transactions
                    (student_id, source_type, source_id, points, timestamp, prev_hash, hash)
                VALUES (?, 'project', ?, ?, ?, ?, ?)
                """,
                (submission["student_id"], source_id, request.points, timestamp, prev_hash, digest),
            )
            connection.execute(
                """
                UPDATE project_submissions
                SET status = 'approved', points_awarded = ?, reviewed_by = ?,
                    reviewed_at = ?, transaction_id = ?
                WHERE id = ?
                """,
                (request.points, teacher_id, timestamp, transaction.lastrowid, submission_id),
            )

        return {
            "submission_id": submission_id,
            "status": "approved",
            "points_awarded": request.points,
            "reviewed_by": teacher_id,
        }

    @router.post("/submissions/{submission_id}/reject")
    def reject_project(
        submission_id: int,
        request: ProjectRejectionRequest,
        teacher_id: int = Depends(require_teacher),
    ):
        reason = request.reason.strip()
        if not reason:
            raise HTTPException(status_code=422, detail="Rejection reason cannot be blank")

        with connect(database_path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            submission = connection.execute(
                "SELECT status FROM project_submissions WHERE id = ?", (submission_id,)
            ).fetchone()
            if submission is None:
                raise HTTPException(status_code=404, detail="Project submission not found")
            if submission["status"] != "pending":
                raise HTTPException(status_code=409, detail="Project submission has already been reviewed")
            connection.execute(
                """
                UPDATE project_submissions
                SET status = 'rejected', reviewed_by = ?, review_reason = ?,
                    reviewed_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (teacher_id, reason, submission_id),
            )

        return {"submission_id": submission_id, "status": "rejected"}

    return router
