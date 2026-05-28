import asyncio
import asyncpg
import bcrypt

async def fix():
    h = bcrypt.hashpw(b"admin123", bcrypt.gensalt()).decode()
    conn = await asyncpg.connect("postgresql://attendance_user:strongpassword@localhost:5432/attendance")
    sql = "UPDATE users SET password_hash = '" + h + "' WHERE username = 'admin'"
    await conn.execute(sql)
    await conn.close()
    print("Done! Hash:", h)

asyncio.run(fix())