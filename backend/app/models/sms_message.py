"""
短信验证码与发件记录 - 对应 schema.sql sms_message 表

H5 候选人邀请验证用：库里只存加盐哈希，明文验证码只通过短信发送；
开发/测试环境额外写 dev_code，供系统「短信消息」页联调查看。
生产环境 dev_code 恒为 NULL，content 也不含明文验证码。
"""
from sqlalchemy import Column, BigInteger, Integer, String, DateTime, func, Index

from app.db.base import Base


class SmsMessage(Base):
    __tablename__ = "sms_message"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    tenant_id = Column(BigInteger, nullable=False, default=1)
    scene = Column(String(32), nullable=False, default="h5_invite_verify")
    phone = Column(String(32), nullable=False, index=True)
    phone_masked = Column(String(32), nullable=False)
    invite_id = Column(BigInteger, nullable=True, index=True)
    profile_id = Column(BigInteger, nullable=True)
    candidate_name = Column(String(64), nullable=True)
    content = Column(String(512), nullable=False)
    code_salt = Column(String(16), nullable=False)
    code_hash = Column(String(64), nullable=False)
    dev_code = Column(String(16), nullable=True)
    status = Column(String(16), nullable=False, default="sent")
    attempts = Column(Integer, nullable=False, default=0)
    expires_at = Column(DateTime, nullable=False)
    used_at = Column(DateTime, nullable=True)
    provider = Column(String(16), nullable=False, default="mock")
    provider_msg_id = Column(String(128), nullable=True)
    fail_reason = Column(String(256), nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("idx_sms_phone_time", "phone", "created_at"),
        Index("idx_sms_invite", "invite_id", "status"),
    )
