"""
编排任务 - 对应 schema.sql orch_task

M7 尚未开发，此处先建只读模型：M8 待办池要从 orch_task 派生
「待确认任务结果 / 失败任务」两类待办（M8.2）。
M7 实现时直接复用本模型，不要另建一份，否则两张表映射会打架。
"""
from sqlalchemy import Column, BigInteger, String, JSON, DateTime, func
from app.db.base import Base


class OrchTask(Base):
    __tablename__ = "orch_task"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    tenant_id = Column(BigInteger, nullable=False, default=1)
    task_no = Column(String(32), nullable=False, unique=True)
    type = Column(String(32), nullable=False, comment="onboarding_package|recommend_package|quarterly_review")
    target_id = Column(BigInteger, nullable=False)
    params = Column(JSON, nullable=True)
    status = Column(String(24), nullable=False, default="pending",
                    comment="pending|running|pending_confirm|done|failed|cancelled|interrupted")
    failed_node = Column(String(32), nullable=True)
    result = Column(JSON, nullable=True)
    created_by = Column(BigInteger, nullable=False)
    confirmed_by = Column(BigInteger, nullable=True)
    confirmed_at = Column(DateTime, nullable=True)
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)
    cost_ms = Column(BigInteger, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)
    # ---------- M7 调度字段 ----------
    retry_count = Column(BigInteger, nullable=False, default=0,
                         comment="已重试次数，上限 3（M7.3-附）")
    max_retries = Column(BigInteger, nullable=False, default=3,
                         comment="最大重试次数")
    next_retry_at = Column(DateTime, nullable=True,
                           comment="下次重试时间点，NULL 表示不重试")
    last_error = Column(String(1024), nullable=True,
                        comment="最后一次错误信息")
