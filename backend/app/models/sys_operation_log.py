"""
操作日志模型 - 对应 schema.sql sys_operation_log 表
M1.5 全量操作日志
"""
from sqlalchemy import Column, Integer, String, ForeignKey, DateTime, func, JSON
from sqlalchemy.orm import relationship
from app.db.base import Base


class SysOperationLog(Base):
    __tablename__ = "sys_operation_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    tenant_id = Column(Integer, default=1, nullable=False, index=True)
    user_id = Column(Integer, nullable=True, index=True)
    user_role = Column(String(32), nullable=True)
    action = Column(String(32), nullable=False, comment="create|read|update|delete|export|query|login")
    module = Column(String(16), nullable=False, comment="m1..m8")
    target_type = Column(String(32), nullable=True)
    target_id = Column(Integer, nullable=True, index=True)
    before_val = Column(JSON, nullable=True)
    after_val = Column(JSON, nullable=True)
    result = Column(String(16), default="success", nullable=False, comment="success|denied|error")
    ip = Column(String(45), nullable=True)
    ua = Column(String(256), nullable=True)
    trace_id = Column(String(64), nullable=True, index=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False, index=True)

    def __repr__(self):
        return f"<SysOperationLog(id={self.id}, action={self.action}, module={self.module})>"