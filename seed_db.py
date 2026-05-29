# seed_db.py
import asyncio
import bcrypt
import sys
import os
import uuid

# Anchors Python to the root directory
sys.path.append(os.getcwd())

from backend.database import engine, AsyncSessionLocal
from backend.models import Base
from sqlalchemy import text

async def init_and_seed():
    print("Connecting to the database and creating tables...")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    print("✅ Database tables initialized successfully!")

    # Generate a secure bcrypt hash for the admin account
    password = "admin123"
    hashed_password = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
    
    async with AsyncSessionLocal() as session:
        # Check if admin already exists in the DEALERS table
        result = await session.execute(
            text("SELECT id FROM dealers WHERE email = 'admin'")
        )
        existing_user = result.fetchone()
        
        if not existing_user:
            print("Seeding default admin user...")
            admin_id = str(uuid.uuid4())
            await session.execute(
                text("""
                INSERT INTO dealers (id, name, email, hashed_password, role) 
                VALUES (:id, :name, :email, :hash, :role)
                """),
                {
                    "id": admin_id,
                    "name": "Super Admin",
                    "email": "admin", # Using 'admin' as the login username
                    "hash": hashed_password, 
                    "role": "super"
                }
            )
            await session.commit()
            print("\n✅ Admin user created successfully!")
            print("   Username: admin")
            print("   Password: admin123")
            print("   Role:     super\n")
        else:
            print("⚠️ Admin user already exists.")

if __name__ == "__main__":
    asyncio.run(init_and_seed())