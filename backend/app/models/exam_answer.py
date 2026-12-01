"""
答卷 - 对应 schema.sql exam_answer
客观题 auto_scored=1；主观题写 ai_draft_score（AI 初评，人工复核可覆盖）
"""
from sqlalchemy import (
    Column, BigInteger, Integer, Numeric, Text, JSON, ForeignKey, UniqueConstraint
)
from app.db.base import Base


class ExamAnswer(Base):
    __tablename__ = "exam_answer"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    task_id = Column(BigInteger, nullable=False, index=True)
    question_id = Column(BigInteger, ForeignKey("exam_question.id"), nullable=False)
    answer = Column(Text, nullable=True)
    is_correct = Column(Integer, nullable=True)
    score = Column(Numeric(5, 2), nullable=True, comment="最终得分（客观题自动/主观题复核后）")
    auto_scored = Column(Integer, nullable=False, default=1)
    ai_draft_score = Column(Numeric(5, 2), nullable=True, comment="AI 初评分，仅供复核参考")
    ai_evidence = Column(JSON, nullable=True)

    __table_args__ = (UniqueConstraint("task_id", "question_id", name="uq_ea"),)
