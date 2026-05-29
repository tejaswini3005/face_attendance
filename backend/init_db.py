# backend/init_db.py
import sys
import os
import asyncio

current_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(current_dir)
sys.path.insert(0, parent_dir)

from backend.database import engine, Base 
from backend.models import Dealer, DealerPermission, Employee, Device, AttendanceLog, VerificationLog

async def create_tables():
    print("Connecting to database...")
    async with engine.begin() as conn:
        
        # We commented this out because we wiped the DB manually!
        # await conn.run_sync(Base.metadata.drop_all) 
        
        print("Creating all tables from updated models.py...")
        await conn.run_sync(Base.metadata.create_all)
        
    print("✅ Database tables created perfectly with correct foreign constraints!")

if __name__ == "__main__":
    asyncio.run(create_tables())