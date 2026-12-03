"""Student points balance API routes."""

from fastapi import APIRouter, HTTPException

from backend.app.db.database import connect


def create_students_router(database_path: str) -> APIRouter:
    router = APIRouter(prefix="/students", tags=["students"])

    @router.get("/{student_id}/balance")
    def get_balance(student_id: int):
        with connect(database_path) as connection:
            student = connection.execute(
                "SELECT id FROM students WHERE id = ?", (student_id,)
            ).fetchone()
            if student is None:
                raise HTTPException(status_code=404, detail="Student not found")

            transactions = connection.execute(
                """
                SELECT id, source_type, source_id, points, timestamp
                FROM transactions
                WHERE student_id = ?
                ORDER BY id DESC
                """,
                (student_id,),
            ).fetchall()

        return {
            "student_id": student_id,
            "balance": sum(transaction["points"] for transaction in transactions),
            "history": [dict(transaction) for transaction in transactions],
        }

    return router
