"""
数据范围模型 - 对应 schema.sql sys_data_scope 表
row级权限：all|dept|dept_and_sub|self
"""
from sqlalchemy import Column, Integer, String, ForeignKey, DateTime, func
from sqlalchemy.orm import relationship
from app.db.base import Base


class SysDataScope(Base):
    __tablename__ = "sys_data_scope"

    id = Column(Integer, primary_key=True, autoincrement=True)
    role_id = Column(Integer, ForeignKey("sys_role.id"), nullable=False, index=True)
    scope_type = Column(String(16), nullable=False, comment="all|dept|dept_and_sub|self")
    subject_types = Column(String(64), nullable=True, comment="employee,candidate 空=全部")
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    # 关系
    role = relationship("SysRole")

    def __repr__(self):
        return f"<SysDataScope(role_id={self.role_id}, scope_type={self.scope_type})>"