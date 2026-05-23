from sqlalchemy import Column, String, DateTime, Integer
from ..database import Base
from datetime import datetime

class Employee(Base):
    __tablename__ = "employees"
    employee_id = Column(String, primary_key=True, index=True)
    name = Column(String, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

class AttendanceLog(Base):
    __tablename__ = "attendance_logs"
    id = Column(Integer, primary_key=True, autoincrement=True)
    employee_id = Column(String, nullable=False)
    status = Column(String, default="present")
    timestamp = Column(DateTime, default=datetime.utcnow)