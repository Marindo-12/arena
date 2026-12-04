"""Privacy-conscious aggregate analytics for staff dashboards."""

from fastapi import APIRouter, Depends

from backend.app.core.dependencies import require_teacher_or_admin
from backend.app.db.database import connect


def create_analytics_router(database_path: str) -> APIRouter:
    router = APIRouter(prefix="/admin", tags=["analytics"])

    @router.get("/analytics")
    def get_analytics(staff_id: int = Depends(require_teacher_or_admin)):
        with connect(database_path) as connection:
            total_students = connection.execute(
                "SELECT COUNT(*) AS count FROM students WHERE role = 'student'"
            ).fetchone()["count"]
            active_students = connection.execute(
                """
                SELECT COUNT(DISTINCT students.id) AS count
                FROM students
                JOIN transactions ON transactions.student_id = students.id
                WHERE students.role = 'student'
                  AND date(transactions.timestamp) >= date('now', '-30 days')
                """
            ).fetchone()["count"]
            point_totals = connection.execute(
                """
                SELECT
                    COALESCE(SUM(CASE WHEN transactions.points > 0 THEN transactions.points ELSE 0 END), 0)
                        AS awarded,
                    COALESCE(SUM(CASE WHEN transactions.points < 0 THEN -transactions.points ELSE 0 END), 0)
                        AS redeemed
                FROM transactions
                JOIN students ON students.id = transactions.student_id
                WHERE students.role = 'student'
                """
            ).fetchone()
            event_checkins = connection.execute(
                """
                SELECT COUNT(*) AS count
                FROM event_checkins
                JOIN students ON students.id = event_checkins.student_id
                WHERE students.role = 'student'
                """
            ).fetchone()["count"]
            source_rows = connection.execute(
                """
                SELECT transactions.source_type, SUM(transactions.points) AS points
                FROM transactions
                JOIN students ON students.id = transactions.student_id
                WHERE students.role = 'student' AND transactions.points > 0
                GROUP BY transactions.source_type
                ORDER BY transactions.source_type
                """
            ).fetchall()
            balances = connection.execute(
                """
                SELECT students.id, COALESCE(SUM(transactions.points), 0) AS balance
                FROM students
                LEFT JOIN transactions ON transactions.student_id = students.id
                WHERE students.role = 'student'
                GROUP BY students.id
                """
            ).fetchall()

        distribution = {"0-99": 0, "100-499": 0, "500+": 0}
        for row in balances:
            balance = row["balance"]
            if balance < 100:
                distribution["0-99"] += 1
            elif balance < 500:
                distribution["100-499"] += 1
            else:
                distribution["500+"] += 1

        return {
            "total_students": total_students,
            "active_students_30d": active_students,
            "points_awarded_total": point_totals["awarded"],
            "points_redeemed_total": point_totals["redeemed"],
            "event_checkins_total": event_checkins,
            "points_by_source": {row["source_type"]: row["points"] for row in source_rows},
            "points_distribution": distribution,
        }

    return router
