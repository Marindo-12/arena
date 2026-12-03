"""Authentication API routes."""

from datetime import datetime, timedelta, timezone

import jwt
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.app.core.security import jwt_secret, verify_password
from backend.app.db.database import connect


class LoginRequest(BaseModel):
    email: str
    password: str


def create_auth_router(database_path: str) -> APIRouter:
    router = APIRouter(prefix="/auth", tags=["auth"])

    @router.post("/login")
    def login(credentials: LoginRequest):
        with connect(database_path) as connection:
            student = connection.execute(
                "SELECT id, password_hash, role FROM students WHERE email = ?",
                (credentials.email,),
            ).fetchone()

        if student is None or not verify_password(credentials.password, student["password_hash"]):
            raise HTTPException(status_code=401, detail="Invalid email or password")

        now = datetime.now(timezone.utc)
        token = jwt.encode(
            {
                "sub": str(student["id"]),
                "role": student["role"],
                "iat": now,
                "exp": now + timedelta(minutes=30),
            },
            jwt_secret(),
            algorithm="HS256",
        )
        return {"access_token": token, "token_type": "bearer", "role": student["role"]}

    return router

