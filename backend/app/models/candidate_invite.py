"""
候选人临时链接模型 - 对应 schema.sql candidate_invite 表
M1.1：不建永久账号，仅临时链接 + 手机验证码
"""
from sqlalchemy import Column, Integer, String, ForeignKey, DateTime, func
from sqlalchemy.orm import relationship
from app.db.base import Base


class CandidateInvite(Base):
    __tablename__ = "candidate_invite"

    id = Column(Integer, primary_key=True, autoincrement=True)
    tenant_id = Column(Integer, default=1, nullable=False, index=True)
    token_hash = Column(String(64), nullable=False, unique=True, index=True, comment="存 SHA256，不存明文")
    profile_id = Column(Integer, nullable=False, index=True)
    phone = Column(String(32), nullable=False)
    purpose = Column(String(24), default="fill_profile", nullable=False, comment="fill_profile|upload_resume")
    expires_at = Column(DateTime, nullable=False, index=True)
    used_at = Column(DateTime, nullable=True, comment="首次换取 accessToken 的时间")
    revoked_at = Column(DateTime, nullable=True)
    access_count = Column(Integer, default=0, nullable=False, comment="兑换次数：链接一次性，正常恒为 1")
    created_by = Column(Integer, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    def __repr__(self):
        return f"<CandidateInvite(id={self.id}, profile_id={self.profile_id})>"