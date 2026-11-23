"""
通知开关 - 本文件为 M8 新增表（schema.sql 第 50 张）

为什么不塞进 sys_user 的 JSON 列：开关是「人 × 类型」的二维结构，
塞进单列后每次读写都要整块反序列化，且无法用唯一键约束防重。
独立表 + UNIQUE(user_id, type) 是更省事且不易出错的形态。

规则（M8.4-附）：
    instant      —— 失败任务 / 超时复核 / 权限审批，**不可关**（写入口拒绝）
    daily_digest —— 每日 9 点摘要，可关
"""
from sqlalchemy import Column, BigInteger, String, Boolean, DateTime, func, UniqueConstraint
from app.db.base import Base


class NotificationSetting(Base):
    __tablename__ = "notification_setting"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, nullable=False)
    type = Column(String(32), nullable=False, comment="instant|daily_digest")
    enabled = Column(Boolean, nullable=False, default=True, comment="1 开启 0 关闭")
    updated_at = Column(
        DateTime, server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("user_id", "type", name="uq_ns"),
    )
