"""
角色权限关联模型 - 对应 schema.sql sys_role_perm 表
"""
from sqlalchemy import Column, Integer, ForeignKey, DateTime, func
from sqlalchemy.orm import relationship
from app.db.base import Base


class SysRolePerm(Base):
    __tablename__ = "sys_role_perm"

    id = Column(Integer, primary_key=True, autoincrement=True)
    role_id = Column(Integer, ForeignKey("sys_role.id"), nullable=False, index=True)
    perm_id = Column(Integer, ForeignKey("sys_permission.id"), nullable=False, index=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    # 关系
    role = relationship("SysRole", back_populates="role_perms")
    perm = relationship("SysPermission", back_populates="role_perms")

    def __repr__(self):
        return f"<SysRolePerm(role_id={self.role_id}, perm_id={self.perm_id})>"