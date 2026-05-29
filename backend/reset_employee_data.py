# File: reset_employee_data.py
import asyncio
from sqlalchemy import text
from backend.database import AsyncSessionLocal  # Adjust import path if your folder layout differs
from backend.services.vector_db import QdrantDB # Adjust import path based on your folder layout

async def purge_system_data():
    print("⚠️ WARNING: This will permanently delete ALL employee profiles and attendance logs.")
    print("Admin and Dealer accounts will NOT be affected.")
    confirm = input("Type 'YES' to confirm execution: ")
    
    if confirm.strip() != "YES":
        print("Aborted.")
        return

    # 1. Clear the Relational Database (SQL)
    print("\n[1/2] Connecting to SQL Database...")
    async with AsyncSessionLocal() as session:
        async with session.begin():
            try:
                # Order matters due to foreign key relationships: clear logs first
                print("Deleting attendance logs...")
                await session.execute(text("DELETE FROM attendance_logs;"))
                
                print("Deleting employee records...")
                await session.execute(text("DELETE FROM employees;"))
                
                print("✅ SQL tables successfully cleared!")
            except Exception as e:
                print(f"❌ SQL execution failed: {e}")
                await session.rollback()
                return

    # 2. Clear the Vector Database (Qdrant)
    print("\n[2/2] Connecting to Qdrant Vector Store...")
    try:
        qdrant_db = QdrantDB()
        qdrant_db.clear_all()
        print("✅ Vector store successfully cleared!")
    except Exception as e:
        print(f"❌ Qdrant execution failed: {e}")
        return

    print("\n🎉 System data reset complete! Database is now fresh.")

if __name__ == "__main__":
    asyncio.run(purge_system_data())