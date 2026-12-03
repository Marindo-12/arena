"""Password hashing helpers."""

import os
import hashlib
import json

import bcrypt
import jwt


def jwt_secret() -> str:
    return os.environ.get("UNIPULSE_JWT_SECRET", "unipulse-demo-secret-change-before-deployment-2026")


def decode_session_token(token: str) -> dict:
    return jwt.decode(token, jwt_secret(), algorithms=["HS256"])


def transaction_hash(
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


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("ascii"))
    except (ValueError, TypeError):
        return False
