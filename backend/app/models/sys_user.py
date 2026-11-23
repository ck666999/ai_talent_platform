"""
用户模型 - 对应 schema.sql sys_user 表
包含 profile_id 关联档案（scope=self 的依据）
"""
from sqlalchemy import Column, Integer, String, ForeignKey, DateTime, func, Boolean
from sqlalchemy.orm import relationship
from app.db.base import Base


class SysUser(Base):
    __tablename__ = "sys_user"

    id = Column(Integer, primary_key=True, autoincrement=True)
    tenant_id = Column(Integer, default=1, nullable=False, index=True)
    username = Column(String(64), nullable=False, unique=True, index=True)
    password_hash = Column(String(128), nullable=False)
    real_name = Column(String(64), nullable=False)
    phone = Column(String(32), nullable=True, index=True)
    email = Column(String(128), nullable=True, index=True)
    dept_id = Column(Integer, ForeignKey("sys_dept.id"), nullable=True, index=True)
    profile_id = Column(Integer, ForeignKey("talent_profile.id"), nullable=True, comment="员工账号对应的档案；候选人无账号故为空")
    status = Column(String(16), default="active", nullable=False, comment="active|disabled|locked")
    fail_count = Column(Integer, default=0, nullable=False)
    locked_until = Column(DateTime, nullable=True)
    last_login_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)
    deleted_at = Column(DateTime, nullable=True)

    # 关系
    dept = relationship("SysDept", foreign_keys=[dept_id])
    profile = relationship("TalentProfile", foreign_keys=[profile_id])
    user_roles = relationship("SysUserRole", back_populates="user")

    def __repr__(self):
        return f"<SysUser(id={self.id}, username={self.username})>"