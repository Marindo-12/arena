"""Reward redemption with balance, stock, and audit-chain checks."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend.app.core.dependencies import require_student
from backend.app.core.security import transaction_hash
from backend.app.db.database import connect


class RedeemRewardRequest(BaseModel):
    reward_id: int = Field(gt=0)


def create_rewards_router(database_path: str) -> APIRouter:
    router = APIRouter(prefix="/rewards", tags=["rewards"])

    @router.post("/redeem", status_code=201)
    def redeem_reward(
        request: RedeemRewardRequest,
        student_id: int = Depends(require_student),
    ):
        with connect(database_path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            reward = connection.execute(
                "SELECT id, title, cost, stock, active FROM rewards WHERE id = ?",
                (request.reward_id,),
            ).fetchone()
            if reward is None:
                raise HTTPException(status_code=404, detail="Reward not found")
            if reward["active"] != 1 or (reward["stock"] is not None and reward["stock"] <= 0):
                raise HTTPException(status_code=409, detail="Reward is unavailable")
            if reward["cost"] <= 0:
                raise HTTPException(status_code=422, detail="Reward cost must be positive")

            balance = connection.execute(
                "SELECT COALESCE(SUM(points), 0) AS balance FROM transactions WHERE student_id = ?",
                (student_id,),
            ).fetchone()["balance"]
            if balance < reward["cost"]:
                raise HTTPException(status_code=409, detail="Insufficient points balance")

            timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
            redemption = connection.execute(
                """
                INSERT INTO redemptions (student_id, reward_id, timestamp, status)
                VALUES (?, ?, ?, 'completed')
                """,
                (student_id, reward["id"], timestamp),
            )
            redemption_id = redemption.lastrowid
            previous = connection.execute(
                "SELECT hash FROM transactions ORDER BY id DESC LIMIT 1"
            ).fetchone()
            prev_hash = previous["hash"] if previous else None
            source_id = str(redemption_id)
            points_spent = reward["cost"]
            digest = transaction_hash(
                student_id,
                "redemption",
                source_id,
                -points_spent,
                timestamp,
                prev_hash,
            )
            connection.execute(
                """
                INSERT INTO transactions
                    (student_id, source_type, source_id, points, timestamp, prev_hash, hash)
                VALUES (?, 'redemption', ?, ?, ?, ?, ?)
                """,
                (student_id, source_id, -points_spent, timestamp, prev_hash, digest),
            )
            if reward["stock"] is not None:
                connection.execute(
                    "UPDATE rewards SET stock = stock - 1 WHERE id = ?",
                    (reward["id"],),
                )
            new_balance = balance - points_spent
            remaining_stock = None if reward["stock"] is None else reward["stock"] - 1

        return {
            "redemption_id": redemption_id,
            "reward_id": reward["id"],
            "reward_title": reward["title"],
            "points_spent": points_spent,
            "balance": new_balance,
            "remaining_stock": remaining_stock,
        }

    return router
