from sqlalchemy import Column, String, Integer, Boolean, DateTime, Float, ForeignKey, Text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
import uuid

# Assuming you import your Base from your existing database config
from .database import Base

def generate_uuid():
    return str(uuid.uuid4())

class Dealer(Base):
    __tablename__ = "dealers"

    id = Column(String, primary_key=True, default=generate_uuid)
    name = Column(String, nullable=False)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    is_active = Column(Boolean, default=True)
    role = Column(String, default="dealer") # Crucial for SuperAdmin vs Dealer logic
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # Relationships
    permissions = relationship("DealerPermission", back_populates="dealer", uselist=False, cascade="all, delete-orphan")
    employees = relationship("Employee", back_populates="dealer", cascade="all, delete-orphan")
    devices = relationship("Device", back_populates="dealer", cascade="all, delete-orphan")
    sessions = relationship("Session", back_populates="dealer", cascade="all, delete-orphan")


class DealerPermission(Base):
    __tablename__ = "dealer_permissions"

    id = Column(String, primary_key=True, default=generate_uuid)
    dealer_id = Column(String, ForeignKey("dealers.id", ondelete="CASCADE"), unique=True)
    
    # Dashboard Permissions
    can_add_employee = Column(Boolean, default=True)
    can_delete_employee = Column(Boolean, default=False)
    can_update_face_id = Column(Boolean, default=False)
    can_modify_attendance = Column(Boolean, default=False)
    can_view_all_logs = Column(Boolean, default=True)
    can_register_devices = Column(Boolean, default=False)

    dealer = relationship("Dealer", back_populates="permissions")


class Employee(Base):
    __tablename__ = "employees"

    # FIX: Changed 'id' to 'employee_id' to match frontend 6-digit LMS ID
    employee_id = Column(String, primary_key=True, index=True)
    dealer_id = Column(String, ForeignKey("dealers.id", ondelete="CASCADE"), nullable=True) # Allow null if superadmin registers them directly
    name = Column(String, nullable=False)
    has_face_registered = Column(Boolean, default=False) # Syncs with Qdrant status
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # Relationships
    dealer = relationship("Dealer", back_populates="employees")
    attendance_logs = relationship("AttendanceLog", back_populates="employee", cascade="all, delete-orphan")
    verification_logs = relationship("VerificationLog", back_populates="employee", cascade="all, delete-orphan")


class Device(Base):
    __tablename__ = "devices"

    id = Column(String, primary_key=True, default=generate_uuid)
    dealer_id = Column(String, ForeignKey("dealers.id", ondelete="CASCADE"), nullable=False)
    name = Column(String, nullable=False) # e.g., "Main Entrance iPad"
    is_active = Column(Boolean, default=True)

    dealer = relationship("Dealer", back_populates="devices")
    verification_logs = relationship("VerificationLog", back_populates="device")


class AttendanceLog(Base):
    __tablename__ = "attendance_logs"

    id = Column(String, primary_key=True, default=generate_uuid)
    # FIX: Explicitly points to employees.employee_id
    employee_id = Column(String, ForeignKey("employees.employee_id", ondelete="CASCADE"), nullable=False)
    status = Column(String, nullable=False) # e.g., "present", "clock_in", "clock_out"
    timestamp = Column(DateTime(timezone=True), server_default=func.now())

    employee = relationship("Employee", back_populates="attendance_logs")


class VerificationLog(Base):
    __tablename__ = "verification_logs"
    """
    Unlike Attendance, this logs EVERY scan attempt, which is crucial for 
    auditing failed attempts, spoofing attacks, and system debugging.
    """
    id = Column(String, primary_key=True, default=generate_uuid)
    # FIX: Explicitly points to employees.employee_id
    employee_id = Column(String, ForeignKey("employees.employee_id", ondelete="CASCADE"), nullable=True)
    device_id = Column(String, ForeignKey("devices.id", ondelete="SET NULL"), nullable=True)
    
    success = Column(Boolean, default=False)
    similarity_score = Column(Float, nullable=True)
    failure_reason = Column(Text, nullable=True) # e.g., "SPOOF_DETECTED", "BELOW_THRESHOLD"
    timestamp = Column(DateTime(timezone=True), server_default=func.now())

    employee = relationship("Employee", back_populates="verification_logs")
    device = relationship("Device", back_populates="verification_logs")


class Session(Base):
    __tablename__ = "sessions"

    id = Column(String, primary_key=True, default=generate_uuid)
    dealer_id = Column(String, ForeignKey("dealers.id", ondelete="CASCADE"), nullable=False)
    token = Column(String, unique=True, index=True, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)

    dealer = relationship("Dealer", back_populates="sessions")