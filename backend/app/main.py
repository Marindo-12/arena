"""FastAPI application factory."""

import os
from pathlib import Path

from fastapi import FastAPI

from backend.app.api.analytics import create_analytics_router
from backend.app.api.attendance import create_attendance_router
from backend.app.api.audit import create_audit_router
from backend.app.api.auth import create_auth_router
from backend.app.api.certifications import create_certifications_router
from backend.app.api.events import create_events_router
from backend.app.api.points import create_points_router
from backend.app.api.passports import create_passport_router
from backend.app.api.projects import create_projects_router
from backend.app.api.quizzes import create_quizzes_router
from backend.app.api.qr import create_qr_router
from backend.app.api.rewards import create_rewards_router
from backend.app.api.students import create_students_router
from backend.app.db.database import initialize_database


def create_app(database_path: str | Path | None = None) -> FastAPI:
    path = Path(database_path or os.environ.get("UNIPULSE_DATABASE_PATH", "unipulse.db"))
    initialize_database(path)

    application = FastAPI(title="UniPulse API")
    application.include_router(create_auth_router(str(path)))
    application.include_router(create_students_router(str(path)))
    application.include_router(create_points_router(str(path)))
    application.include_router(create_attendance_router(str(path)))
    application.include_router(create_projects_router(str(path)))
    application.include_router(create_audit_router(str(path)))
    application.include_router(create_certifications_router(str(path)))
    application.include_router(create_events_router(str(path)))
    application.include_router(create_rewards_router(str(path)))
    application.include_router(create_qr_router(str(path)))
    application.include_router(create_analytics_router(str(path)))
    application.include_router(create_passport_router(str(path)))
    application.include_router(create_quizzes_router(str(path)))
    return application


app = create_app()
