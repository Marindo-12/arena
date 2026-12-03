"""Audit-chain verification endpoint."""

from fastapi import APIRouter

from backend.app.core.security import transaction_hash
from backend.app.db.database import connect


def create_audit_router(database_path: str) -> APIRouter:
    router = APIRouter(prefix="/audit", tags=["audit"])

    @router.get("/verify")
    def verify_audit_chain():
        with connect(database_path) as connection:
            transactions = connection.execute(
                """
                SELECT id, student_id, source_type, source_id, points, timestamp, prev_hash, hash
                FROM transactions
                ORDER BY id
                """
            ).fetchall()

        previous_hash = None
        for index, transaction in enumerate(transactions, start=1):
            expected_hash = transaction_hash(
                transaction["student_id"],
                transaction["source_type"],
                transaction["source_id"],
                transaction["points"],
                transaction["timestamp"],
                transaction["prev_hash"],
            )
            if transaction["prev_hash"] != previous_hash or transaction["hash"] != expected_hash:
                return {
                    "valid": False,
                    "checked_transactions": index,
                    "broken_transaction_id": transaction["id"],
                }
            previous_hash = transaction["hash"]

        return {
            "valid": True,
            "checked_transactions": len(transactions),
            "broken_transaction_id": None,
        }

    return router
