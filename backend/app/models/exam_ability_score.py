"""
能力分表模型 - 对应 schema.sql exam_ability_score
由 M5 测评写入；M6 只读
"""
from sqlalchemy import Column, BigInteger, String, Numeric, Date, JSON, DateTime, func, UniqueConstraint
from app.db.base import Base


class ExamAbilityScore(Base):
    __tablename__ = "exam_ability_score"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    exam_task_id = Column(BigInteger, nullable=False)
    profile_id = Column(BigInteger, nullable=False, index=True)
    dim_code = Column(String(24), nullable=False)
    score = Column(Numeric(4, 2), nullable=False)
    weighted = Column(Numeric(6, 2), nullable=True)
    evidence = Column(JSON, nullable=True)
    measured_at = Column(Date, nullable=False)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    __table_args__ = (UniqueConstraint("exam_task_id", "dim_code", name="uq_eas"),)
