import asyncio
import bcrypt
from backend.database import AsyncSessionLocal
from sqlalchemy import text

async def reset():
    password = "secret"
    hashed = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode()
    print(f"New hash: {hashed}")
    
    async with AsyncSessionLocal() as session:
        await session.execute(
            text("UPDATE users SET password_hash = :p WHERE username = 'admin'"),
            {"p": hashed}
        )
        await session.commit()
        print("Password reset to 'secret' successfully!")

asyncio.run(reset())