import sys
import os
import asyncio
from sqlalchemy import text

# Inject path for execution
current_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(current_dir)
sys.path.insert(0, parent_dir)

from backend.database import engine

async def migrate_permissions():
    print("[MIGRATION] Connecting to PostgreSQL database...")
    async with engine.begin() as conn:
        try:
            print("[MIGRATION] Checking/adding column 'can_update_face_id'...")
            await conn.execute(text("ALTER TABLE dealer_permissions ADD COLUMN IF NOT EXISTS can_update_face_id BOOLEAN DEFAULT FALSE"))
            
            print("[MIGRATION] Checking/adding column 'can_modify_attendance'...")
            await conn.execute(text("ALTER TABLE dealer_permissions ADD COLUMN IF NOT EXISTS can_modify_attendance BOOLEAN DEFAULT FALSE"))
            
        except Exception as e:
            print(f"[MIGRATION] ERROR: Error altering table: {e}")
            raise e
            
    print("[MIGRATION] SUCCESS: Successfully updated dealer_permissions table columns!")

if __name__ == "__main__":
    asyncio.run(migrate_permissions())
