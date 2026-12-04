"""Ed25519 Skills Passport issuance and public verification."""

import base64
import binascii
import hashlib
import json
import os
from datetime import datetime, timezone

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import APIRouter, Depends, HTTPException

from backend.app.core.dependencies import require_student
from backend.app.core.security import jwt_secret
from backend.app.db.database import connect

ISSUER = "ENSA Khouribga"


def _signing_key() -> Ed25519PrivateKey:
    configured_key = os.environ.get("UNIPULSE_PASSPORT_PRIVATE_KEY")
    if configured_key:
        try:
            encoded_key = configured_key.encode("ascii")
            raw_key = base64.urlsafe_b64decode(encoded_key + b"=" * (-len(encoded_key) % 4))
        except (UnicodeEncodeError, binascii.Error) as exc:
            raise RuntimeError("UNIPULSE_PASSPORT_PRIVATE_KEY must be URL-safe base64") from exc
        if len(raw_key) != 32:
            raise RuntimeError("UNIPULSE_PASSPORT_PRIVATE_KEY must encode exactly 32 bytes")
        return Ed25519PrivateKey.from_private_bytes(raw_key)

    # Stable local demo key; configure UNIPULSE_PASSPORT_PRIVATE_KEY outside the repo for deployment.
    seed = hashlib.sha256(
        ("UniPulse demo passport signing key:" + jwt_secret()).encode("utf-8")
    ).digest()
    return Ed25519PrivateKey.from_private_bytes(seed)


def _canonical_payload(payload: dict) -> bytes:
    return json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def create_passport_router(database_path: str) -> APIRouter:
    router = APIRouter(tags=["passport"])

    @router.get("/passport/{student_id}", status_code=201)
    def issue_passport(student_id: int, authenticated_student_id: int = Depends(require_student)):
        if student_id != authenticated_student_id:
            raise HTTPException(status_code=403, detail="Students can issue only their own passport")

        with connect(database_path) as connection:
            student = connection.execute(
                "SELECT id, name, faculty, year FROM students WHERE id = ?", (student_id,)
            ).fetchone()
            if student is None:
                raise HTTPException(status_code=404, detail="Student not found")

            projects = connection.execute(
                """
                SELECT title FROM project_submissions
                WHERE student_id = ? AND status = 'approved'
                ORDER BY reviewed_at, id
                """,
                (student_id,),
            ).fetchall()
            certifications = connection.execute(
                """
                SELECT title, certification_type, issuer FROM certifications
                WHERE student_id = ? ORDER BY issued_at, id
                """,
                (student_id,),
            ).fetchall()
            events = connection.execute(
                """
                SELECT events.title, events.event_type FROM event_checkins
                JOIN events ON events.id = event_checkins.event_id
                WHERE event_checkins.student_id = ? ORDER BY event_checkins.checked_at, event_checkins.id
                """,
                (student_id,),
            ).fetchall()

        issued_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        payload = {
            "version": 1,
            "issuer": ISSUER,
            "issued_at": issued_at,
            "student": {
                "id": student["id"],
                "name": student["name"],
                "faculty": student["faculty"],
                "year": student["year"],
            },
            "achievements": {
                "projects": [row["title"] for row in projects],
                "certifications": [
                    {
                        "title": row["title"],
                        "type": row["certification_type"],
                        "issuer": row["issuer"],
                    }
                    for row in certifications
                ],
                "events": [
                    {"title": row["title"], "type": row["event_type"]}
                    for row in events
                ],
            },
        }
        payload_bytes = _canonical_payload(payload)
        private_key = _signing_key()
        signature = private_key.sign(payload_bytes)
        signature_text = base64.b64encode(signature).decode("ascii")
        public_key = private_key.public_key().public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        )

        with connect(database_path) as connection:
            cursor = connection.execute(
                """
                INSERT INTO passports (student_id, json_payload, signature, issued_at)
                VALUES (?, ?, ?, ?)
                """,
                (student_id, payload_bytes.decode("utf-8"), signature_text, issued_at),
            )
            passport_code = cursor.lastrowid

        return {
            "passport_code": passport_code,
            "payload": payload,
            "signature": signature_text,
            "algorithm": "Ed25519",
            "public_key": base64.b64encode(public_key).decode("ascii"),
            "verification_path": f"/verify/{passport_code}",
        }

    @router.get("/verify/{code}")
    def verify_passport(code: int):
        with connect(database_path) as connection:
            passport = connection.execute(
                "SELECT json_payload, signature, issued_at FROM passports WHERE id = ?",
                (code,),
            ).fetchone()
        if passport is None:
            raise HTTPException(status_code=404, detail="Passport not found")

        valid = False
        try:
            signature = base64.b64decode(passport["signature"], validate=True)
            _signing_key().public_key().verify(
                signature, passport["json_payload"].encode("utf-8")
            )
            valid = True
        except (InvalidSignature, ValueError, binascii.Error):
            valid = False

        result = {
            "valid": valid,
            "issuer": ISSUER,
            "issued_at": passport["issued_at"],
        }
        if valid:
            result["passport"] = json.loads(passport["json_payload"])
        return result

    return router
