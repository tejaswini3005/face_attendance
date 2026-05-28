import asyncio
from backend.database import AsyncSessionLocal
from backend.auth import get_password_hash, verify_password
from sqlalchemy import text

async def check():
    print("Connecting to database...")
    async with AsyncSessionLocal() as session:
        result = await session.execute(text("SELECT * FROM users"))
        rows = result.fetchall()
        print(f"Total users found: {len(rows)}")
        for row in rows:
            print(f"Row: {row}")
            test = verify_password("admin123", row[2])
            print(f"admin123 matches: {test}")

asyncio.run(check())
print("Done!")