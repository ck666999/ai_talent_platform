"""
站内通知 - 对应 schema.sql notification（M8.4）

与待办解耦（M8.4-附）：待办处理后消失，通知记录保留 30 天供回溯。
channel 字段为二期企业微信/邮件预留，本期固定 inapp——
M8.4 要求通知服务「可替换渠道」，不把站内写死在调用方。
"""
from sqlalchemy import Column, BigInteger, String, Text, DateTime, func, Index
from app.db.base import Base


class Notification(Base):
    __tablename__ = "notification"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    tenant_id = Column(BigInteger, nullable=False, default=1)
    user_id = Column(BigInteger, nullable=False)

    # instant（失败任务/超时复核/权限审批）| daily_digest（早 9 点摘要）| system
    type = Column(String(32), nullable=False)
    title = Column(String(256), nullable=False)
    content = Column(Text, nullable=True)
    link_url = Column(String(512), nullable=True)

    read_at = Column(DateTime, nullable=True)
    channel = Column(String(16), nullable=False, default="inapp")
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("idx_nt_user", "user_id", "created_at"),
    )
