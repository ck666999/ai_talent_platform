"""
角色模型 - 对应 schema.sql sys_role 表
"""
from sqlalchemy import Column, Integer, String, Boolean, DateTime, func
from sqlalchemy.orm import relationship
from app.db.base import Base


class SysRole(Base):
    __tablename__ = "sys_role"

    id = Column(Integer, primary_key=True, autoincrement=True)
    tenant_id = Column(Integer, default=1, nullable=False, index=True)
    code = Column(String(32), nullable=False, unique=True, index=True, comment="sys_admin|hr_lead|hr_specialist|biz_lead|employee")
    name = Column(String(64), nullable=False)
    description = Column(String(256), nullable=True)
    is_builtin = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    # 关系
    user_roles = relationship("SysUserRole", back_populates="role")
    role_perms = relationship("SysRolePerm", back_populates="role")

    def __repr__(self):
        return f"<SysRole(id={self.id}, code={self.code})>"