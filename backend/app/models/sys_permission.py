"""
权限点模型 - 对应 schema.sql sys_permission 表
"""
from sqlalchemy import Column, Integer, String, DateTime, func
from sqlalchemy.orm import relationship
from app.db.base import Base


class SysPermission(Base):
    __tablename__ = "sys_permission"

    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String(64), nullable=False, unique=True, index=True, comment="talent:read")
    name = Column(String(128), nullable=False)
    module = Column(String(16), nullable=False, comment="m1..m8")
    type = Column(String(16), default="action", nullable=False, comment="menu|action|data|field")
    sort_no = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    # 关系
    role_perms = relationship("SysRolePerm", back_populates="perm")

    def __repr__(self):
        return f"<SysPermission(id={self.id}, code={self.code})>"