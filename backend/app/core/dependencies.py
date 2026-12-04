"""JWT-backed role dependencies for API routes."""

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.app.core.security import decode_session_token

bearer_scheme = HTTPBearer(auto_error=False)


def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict:
    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        return decode_session_token(credentials.credentials)
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired session token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def _user_id(payload: dict) -> int:
    try:
        return int(payload["sub"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=401, detail="Invalid session token") from exc


def require_teacher(payload: dict = Depends(current_user)) -> int:
    if payload.get("role") != "teacher":
        raise HTTPException(status_code=403, detail="Teacher role required")
    return _user_id(payload)


def require_student(payload: dict = Depends(current_user)) -> int:
    if payload.get("role") != "student":
        raise HTTPException(status_code=403, detail="Student role required")
    return _user_id(payload)


def require_teacher_or_admin(payload: dict = Depends(current_user)) -> int:
    if payload.get("role") not in {"teacher", "admin"}:
        raise HTTPException(status_code=403, detail="Teacher or admin role required")
    return _user_id(payload)
