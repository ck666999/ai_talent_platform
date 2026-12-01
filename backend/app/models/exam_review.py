"""
复核记录 - 对应 schema.sql exam_review
一次任务一条汇总复核；override_ai 标记人工分是否覆盖了 AI 初评
"""
from sqlalchemy import Column, BigInteger, Numeric, Text, Integer, DateTime, func, Index
from app.db.base import Base


class ExamReview(Base):
    __tablename__ = "exam_review"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    task_id = Column(BigInteger, nullable=False)
    reviewer_id = Column(BigInteger, nullable=False)
    score = Column(Numeric(5, 2), nullable=False, comment="复核后的总分")
    reason = Column(Text, nullable=True)
    override_ai = Column(Integer, nullable=False, default=0)
    reviewed_at = Column(DateTime, server_default=func.now(), nullable=False)

    __table_args__ = (Index("idx_er_task", "task_id"),)
