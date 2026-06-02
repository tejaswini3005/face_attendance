"""
seed_db.py — Run once on a fresh environment to initialize the database.

Usage:
    python seed_db.py
    python seed_db.py --password yourpassword

What it does:
    1. Creates all tables (dealers, employees, attendance_logs,
       verification_logs, location_overrides, dealer_permissions,
       devices, sessions)
    2. Seeds a super admin account
    3. Initializes the Qdrant vector collection
"""

import asyncio
import bcrypt
import uuid
import sys
import os
import argparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from backend.database import engine, AsyncSessionLocal
from backend.models import Base
from sqlalchemy import text


async def create_tables():
    print("Creating database tables...")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    print("  Tables ready.")


async def seed_admin(password: str):
    async with AsyncSessionLocal() as session:
        existing = (await session.execute(
            text("SELECT id FROM dealers WHERE email = 'admin'")
        )).fetchone()

        if existing:
            print("  Super admin already exists — skipping.")
            return

        admin_id = str(uuid.uuid4())
        hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()

        await session.execute(text("""
            INSERT INTO dealers (id, name, email, hashed_password, role, is_active)
            VALUES (:id, 'Super Admin', 'admin', :hash, 'super', true)
        """), {"id": admin_id, "hash": hashed})

        await session.execute(text("""
            INSERT INTO dealer_permissions (
                id, dealer_id,
                can_add_employee, can_delete_employee, can_update_face_id,
                can_modify_attendance, can_view_all_logs, can_register_devices
            ) VALUES (
                :id, :dealer_id,
                true, true, true, true, true, true
            )
        """), {"id": str(uuid.uuid4()), "dealer_id": admin_id})

        await session.commit()
        print(f"  Super admin created  |  username: admin  |  password: {password}")


def init_qdrant():
    try:
        from qdrant_client import QdrantClient
        from qdrant_client.models import Distance, VectorParams

        client = QdrantClient(path="./qdrant_data")
        collections = [c.name for c in client.get_collections().collections]
        if "face_embeddings" not in collections:
            client.create_collection(
                collection_name="face_embeddings",
                vectors_config=VectorParams(size=512, distance=Distance.COSINE)
            )
            print("  Qdrant collection 'face_embeddings' created.")
        else:
            print("  Qdrant collection already exists — skipping.")
    except Exception as e:
        print(f"  Qdrant init skipped: {e}")


async def main(password: str):
    print("\n=== Face Attendance System — DB Setup ===\n")

    await create_tables()
    await seed_admin(password)
    init_qdrant()

    print("\nSetup complete. You can now start the backend.\n")
    print("  Default login:")
    print("    Username : admin")
    print(f"    Password : {password}")
    print("    Role     : super\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--password", default="admin123",
                        help="Password for the super admin account (default: admin123)")
    args = parser.parse_args()
    asyncio.run(main(args.password))
