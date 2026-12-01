"""
试卷 - 对应 schema.sql exam_paper
question_ids 用 JSON 存题目 ID 数组（MySQL 无数组类型）
"""
from sqlalchemy import Column, BigInteger, String, Numeric, JSON, DateTime, func
from app.db.base import Base


class ExamPaper(Base):
    __tablename__ = "exam_paper"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    name = Column(String(128), nullable=True)
    category = Column(String(32), nullable=True)
    question_ids = Column(JSON, nullable=False)
    total_score = Column(Numeric(6, 2), nullable=True)
    generator = Column(String(16), nullable=True, default="rule", comment="rule|manual")
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
