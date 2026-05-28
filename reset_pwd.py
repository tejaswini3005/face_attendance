import asyncio
from backend.database import AsyncSessionLocal
from backend.auth import get_password_hash
from sqlalchemy import text

async def reset():
    async with AsyncSessionLocal() as session:
        await session.execute(
            text("UPDATE users SET password_hash = :p WHERE username = :u"),
            {"p": get_password_hash("admin123"), "u": "admin"}
        )
        await session.commit()
        print("Password reset to admin123 successfully!")

asyncio.run(reset())