"""
测评任务 - 对应 schema.sql exam_task
状态机：pending → running → submitted → reviewing → scored → confirmed
token 一次性答题链接（M5.6），switch_count 只记录不判无效
"""
from sqlalchemy import (
    Column, BigInteger, String, Integer, DateTime, func, Index
)
from app.db.base import Base


class ExamTask(Base):
    __tablename__ = "exam_task"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    tenant_id = Column(BigInteger, nullable=False, default=1)
    paper_id = Column(BigInteger, nullable=False)
    profile_id = Column(BigInteger, nullable=False, index=True)
    batch_name = Column(String(64), nullable=False, comment="批次标记（M5.6 统计按批次分组）")
    token = Column(String(64), nullable=False, unique=True, comment="一次性答题 token")
    status = Column(String(16), nullable=False, default="pending",
                    comment="pending|running|submitted|reviewing|scored|confirmed|expired")
    deadline_at = Column(DateTime, nullable=True)
    submitted_at = Column(DateTime, nullable=True)
    duration_sec = Column(Integer, nullable=True)
    switch_count = Column(Integer, nullable=False, default=0, comment="切屏次数，只记录不判无效")
    created_by = Column(BigInteger, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        Index("idx_et_profile", "profile_id", "created_at"),
        Index("idx_et_status", "status"),
    )
