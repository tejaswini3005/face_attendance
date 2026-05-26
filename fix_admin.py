import asyncio
import bcrypt
import sys
sys.path.append('.') 
from backend.database import AsyncSessionLocal
from sqlalchemy import text

async def fix():
    # Generate a fresh hash using your exact local environment
    new_hash = bcrypt.hashpw(b"admin123", bcrypt.gensalt()).decode("utf-8")
    
    async with AsyncSessionLocal() as session:
        # Update the admin user
        await session.execute(
            text("UPDATE users SET password_hash = :hash WHERE username = 'admin'"), 
            {"hash": new_hash}
        )
        await session.commit()
    print("✅ Admin password securely reset to: admin123")

asyncio.run(fix())
