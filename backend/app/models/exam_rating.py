"""
评级表模型 - 对应 schema.sql exam_rating（M5 写入，M6 只读确认评级）
"""
from sqlalchemy import Column, BigInteger, String, Numeric, Text, DateTime, func
from app.db.base import Base


class ExamRating(Base):
    __tablename__ = "exam_rating"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    exam_task_id = Column(BigInteger, nullable=False)
    profile_id = Column(BigInteger, nullable=False, index=True)
    sys_grade = Column(String(2), nullable=True)
    final_grade = Column(String(2), nullable=True)
    total_score = Column(Numeric(6, 2), nullable=True)
    confirmed_by = Column(BigInteger, nullable=True)
    confirmed_at = Column(DateTime, nullable=True)
    confirm_reason = Column(Text, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
