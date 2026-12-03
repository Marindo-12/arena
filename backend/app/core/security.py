"""Password hashing helpers."""

import os

import bcrypt
import jwt


def jwt_secret() -> str:
    return os.environ.get("UNIPULSE_JWT_SECRET", "unipulse-demo-secret-change-before-deployment-2026")


def decode_session_token(token: str) -> dict:
    return jwt.decode(token, jwt_secret(), algorithms=["HS256"])


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("ascii"))
    except (ValueError, TypeError):
        return False
