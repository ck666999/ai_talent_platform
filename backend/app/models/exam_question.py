"""
题库 - 对应 schema.sql exam_question
qtype: single|multiple|judge|subjective；difficulty: easy|medium|hard
dim_code 六维用于「维度得分 → 能力画像」（M5.4）
"""
from sqlalchemy import (
    Column, BigInteger, String, Integer, Numeric, Text, DateTime, func, Index
)
from sqlalchemy.orm import relationship
from app.db.base import Base


class ExamQuestion(Base):
    __tablename__ = "exam_question"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    tenant_id = Column(BigInteger, nullable=False, default=1)
    category = Column(String(32), nullable=False, comment="tech|sales|function|management")
    qtype = Column(String(16), nullable=False, comment="single|multiple|judge|subjective")
    difficulty = Column(String(8), nullable=False, comment="easy|medium|hard")
    stem = Column(Text, nullable=False)
    answer = Column(Text, nullable=True)
    knowledge_point = Column(String(128), nullable=True)
    dim_code = Column(String(24), nullable=True, comment="能力维度（六维之一）")
    score = Column(Numeric(5, 2), nullable=False, default=5)
    discrimination = Column(Numeric(4, 3), nullable=True, default=1.0)
    last_used_at = Column(DateTime, nullable=True, comment="组卷时降权依据：近 3 个月用过降权")
    enabled = Column(Integer, nullable=False, default=1)
    created_by = Column(BigInteger, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)
    deleted_at = Column(DateTime, nullable=True)

    options = relationship(
        "ExamQuestionOption", back_populates="question", cascade="all, delete-orphan"
    )

    __table_args__ = (Index("idx_eq_pick", "category", "difficulty", "deleted_at"),)
