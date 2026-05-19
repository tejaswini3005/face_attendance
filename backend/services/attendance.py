from ..database import AsyncSessionLocal
from sqlalchemy import text
import numpy as np

async def register_employee(employee_id: str, name: str, embedding: np.ndarray):
    async with AsyncSessionLocal() as session:
        stmt = text("""
            INSERT INTO employees (employee_id, name, embedding)
            VALUES (:eid, :name, :emb)
        """)
        await session.execute(stmt, {
            "eid": employee_id,
            "name": name,
            "emb": str(embedding.tolist())
        })
        await session.commit()

async def find_closest_match(embedding: np.ndarray, threshold: float):
    async with AsyncSessionLocal() as session:
        query = text("""
            SELECT employee_id, name, embedding <=> :emb AS distance
            FROM employees
            ORDER BY distance ASC
            LIMIT 1
        """)
        result = await session.execute(query, {"emb": str(embedding.tolist())})
        row = result.fetchone()
        if row and row.distance <= threshold:
            return {"employee_id": row.employee_id, "name": row.name, "distance": float(row.distance)}
        return None

async def log_attendance(employee_id: str, status: str = "present"):
    async with AsyncSessionLocal() as session:
        stmt = text("""
            INSERT INTO attendance_logs (employee_id, status, timestamp)
            VALUES (:eid, :status, NOW())
        """)
        await session.execute(stmt, {"eid": employee_id, "status": status})
        await session.commit()

async def delete_employee(employee_id: str):
    async with AsyncSessionLocal() as session:
        await session.execute(
            text("DELETE FROM employees WHERE employee_id = :eid"),
            {"eid": employee_id}
        )
        await session.execute(
            text("DELETE FROM attendance_logs WHERE employee_id = :eid"),
            {"eid": employee_id}
        )
        await session.commit()
        return True

async def update_employee_name(employee_id: str, new_name: str):
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("UPDATE employees SET name = :name WHERE employee_id = :eid"),
            {"name": new_name, "eid": employee_id}
        )
        await session.commit()
        return result.rowcount > 0

async def update_employee_embedding(employee_id: str, embedding: np.ndarray):
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("UPDATE employees SET embedding = :emb WHERE employee_id = :eid"),
            {"emb": str(embedding.tolist()), "eid": employee_id}
        )
        await session.commit()
        return result.rowcount > 0

async def list_employees():
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("SELECT employee_id, name, created_at FROM employees ORDER BY created_at DESC")
        )
        rows = result.fetchall()
        return [{"employee_id": r[0], "name": r[1], "created_at": str(r[2])} for r in rows]