"""
教育经历 - 对应 schema.sql talent_edu
"""
from sqlalchemy import Column, BigInteger, String, Integer, DateTime, func, Index, ForeignKey
from sqlalchemy.orm import relationship
from app.db.base import Base


class TalentEdu(Base):
    __tablename__ = "talent_edu"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    profile_id = Column(BigInteger, ForeignKey("talent_profile.id"), nullable=False, index=True)
    school = Column(String(128), nullable=True)
    major = Column(String(128), nullable=True)
    degree = Column(String(16), nullable=True)
    start_month = Column(String(7), nullable=True)
    end_month = Column(String(7), nullable=True)
    is_full_time = Column(Integer, nullable=True, comment="1=全日制")
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    deleted_at = Column(DateTime, nullable=True)

    profile = relationship("TalentProfile", back_populates="educations")

    __table_args__ = (Index("idx_te_profile", "profile_id", "deleted_at"),)
