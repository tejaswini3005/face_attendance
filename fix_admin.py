import asyncio
import bcrypt
import sys
sys.path.append('.') 
from backend.database import AsyncSessionLocal
from sqlalchemy import text

async def fix():
    new_hash = bcrypt.hashpw(b"admin123", bcrypt.gensalt()).decode("utf-8")
    
    async with AsyncSessionLocal() as session:
        await session.execute(
            text("""
                INSERT INTO users (username, password_hash, role)
                VALUES ('admin', :hash, 'super')
                ON CONFLICT (username) DO UPDATE SET password_hash = :hash
            """),
            {"hash": new_hash}
        )
        await session.commit()
    print("✅ Admin user ready — username: admin, password: admin123")

asyncio.run(fix())