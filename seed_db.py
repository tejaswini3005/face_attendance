# seed_db.py

import asyncio
import bcrypt
import sys
import os
import uuid

sys.path.append(os.getcwd())

from backend.database import engine, AsyncSessionLocal
from backend.models import Base
from sqlalchemy import text


async def init_and_seed():
    print("Connecting to database and creating tables...")

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    print("✅ Database tables initialized successfully!")

    password = "admin123"
    hashed_password = bcrypt.hashpw(
        password.encode("utf-8"),
        bcrypt.gensalt()
    ).decode("utf-8")

    async with AsyncSessionLocal() as session:

        # Check if admin exists
        result = await session.execute(
            text("SELECT id FROM dealers WHERE email = 'admin'")
        )
        existing_user = result.fetchone()

        if not existing_user:

            print("Seeding default admin user...")

            admin_id = str(uuid.uuid4())

            await session.execute(
                text("""
                    INSERT INTO dealers (
                        id,
                        name,
                        email,
                        hashed_password,
                        role,
                        is_active,
                        latitude,
                        longitude,
                        radius_meters
                    )
                    VALUES (
                        :id,
                        :name,
                        :email,
                        :hash,
                        :role,
                        true,
                        :latitude,
                        :longitude,
                        :radius
                    )
                """),
                {
                    "id": admin_id,
                    "name": "Super Admin",
                    "email": "admin",
                    "hash": hashed_password,
                    "role": "super",

                    # Default location (change as needed)
                    "latitude": 18.5204,
                    "longitude": 73.8567,
                    "radius": 100.0,
                }
            )

            # Create full permissions record
            await session.execute(
                text("""
                    INSERT INTO dealer_permissions (
                        id,
                        dealer_id,
                        can_add_employee,
                        can_delete_employee,
                        can_update_face_id,
                        can_modify_attendance,
                        can_view_all_logs,
                        can_register_devices
                    )
                    VALUES (
                        :id,
                        :dealer_id,
                        true,
                        true,
                        true,
                        true,
                        true,
                        true
                    )
                """),
                {
                    "id": str(uuid.uuid4()),
                    "dealer_id": admin_id
                }
            )

            await session.commit()

            print("\n✅ Admin user created successfully!")
            print("   Username: admin")
            print("   Password: admin123")
            print("   Role:     super")
            print("   Permissions: FULL ACCESS\n")

        else:
            print("⚠️ Admin user already exists.")


if __name__ == "__main__":
    asyncio.run(init_and_seed())