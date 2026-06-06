"""
seed_db.py — Run once on a fresh environment to bootstrap the database.

Usage:
    python seed_db.py
    python seed_db.py --password yourpassword

What it does:
    1. Creates all tables from current models
    2. Seeds a super admin dealer account with full permissions
    3. Initialises the Qdrant vector collection
"""

import asyncio
import argparse
import os
import sys
import uuid

import bcrypt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sqlalchemy import text
from backend.database import engine, AsyncSessionLocal
from backend.models import Base


async def create_tables():
    print("[ 1/3 ] Creating tables...")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    print("        Done.")


async def seed_super_admin(password: str):
    print("[ 2/3 ] Seeding super admin...")
    async with AsyncSessionLocal() as session:
        existing = (await session.execute(
            text("SELECT id FROM dealers WHERE email = 'admin'")
        )).fetchone()

        if existing:
            print("        Already exists — skipping.")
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
                :pid, :dealer_id,
                true, true, true, true, true, true
            )
        """), {"pid": str(uuid.uuid4()), "dealer_id": admin_id})

        await session.commit()
        print(f"        Created  |  username: admin  |  password: {password}")


def init_qdrant():
    print("[ 3/3 ] Initialising Qdrant collection...")
    try:
        from backend.config import settings
        from qdrant_client import QdrantClient
        from qdrant_client.models import Distance, VectorParams

        if getattr(settings, "QDRANT_URL", ""):
            client = QdrantClient(url=settings.QDRANT_URL, api_key=settings.QDRANT_API_KEY)
        else:
            client = QdrantClient(path="./qdrant_data")

        collection = settings.QDRANT_COLLECTION
        existing = [c.name for c in client.get_collections().collections]

        if collection not in existing:
            client.create_collection(
                collection_name=collection,
                vectors_config=VectorParams(size=settings.VECTOR_SIZE, distance=Distance.COSINE)
            )
            print(f"        Collection '{collection}' created (size={settings.VECTOR_SIZE}).")
        else:
            print(f"        Collection '{collection}' already exists — skipping.")
    except Exception as e:
        print(f"        Qdrant skipped: {e}")


async def main(password: str):
    print("\n=== Face Attendance — DB Seed ===\n")
    await create_tables()
    await seed_super_admin(password)
    init_qdrant()
    print("\n=== Done ===")
    print(f"  Login → username: admin  |  password: {password}  |  role: super\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--password", default="admin123",
                        help="Super admin password (default: admin123)")
    args = parser.parse_args()
    asyncio.run(main(args.password))
