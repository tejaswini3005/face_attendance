 
import asyncio
from backend.database import AsyncSessionLocal
from sqlalchemy import text

async def check():
    async with AsyncSessionLocal() as session:
        result = await session.execute(text('SELECT id, username, role FROM users'))
        rows = result.fetchall()
        if not rows:
            print('NO USERS IN DATABASE')
        for r in rows:
            print(r)

asyncio.run(check())