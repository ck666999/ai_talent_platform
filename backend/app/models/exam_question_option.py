"""
题目选项 - 对应 schema.sql exam_question_option
"""
from sqlalchemy import Column, BigInteger, String, Integer, Text, ForeignKey, UniqueConstraint
from sqlalchemy.orm import relationship
from app.db.base import Base


class ExamQuestionOption(Base):
    __tablename__ = "exam_question_option"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    question_id = Column(BigInteger, ForeignKey("exam_question.id"), nullable=False, index=True)
    opt_key = Column(String(2), nullable=False, comment="A/B/C/D…")
    content = Column(Text, nullable=False)
    sort_no = Column(Integer, nullable=False, default=0)

    question = relationship("ExamQuestion", back_populates="options")

    __table_args__ = (UniqueConstraint("question_id", "opt_key", name="uq_eqo"),)
