"""
部门模型 - 对应 schema.sql sys_dept 表
"""
from sqlalchemy import Column, Integer, String, ForeignKey, DateTime, func, Text
from sqlalchemy.orm import relationship
from app.db.base import Base


class SysDept(Base):
    __tablename__ = "sys_dept"

    id = Column(Integer, primary_key=True, autoincrement=True)
    tenant_id = Column(Integer, default=1, nullable=False, index=True)
    parent_id = Column(Integer, ForeignKey("sys_dept.id"), nullable=True, index=True)
    name = Column(String(128), nullable=False)
    path = Column(String(512), nullable=False, comment="部门路径，如 /1/12/128/")
    leader_id = Column(Integer, ForeignKey("sys_user.id"), nullable=True, comment="部门负责人ID")
    sort_no = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)
    deleted_at = Column(DateTime, nullable=True)

    # 关系
    parent = relationship("SysDept", remote_side=[id], backref="children")
    leader = relationship("SysUser", foreign_keys=[leader_id])

    def __repr__(self):
        return f"<SysDept(id={self.id}, name={self.name})>"