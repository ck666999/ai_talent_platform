"""
工作经历 - 对应 schema.sql talent_work_exp
M6「行业经验」基于完整经历列表计算，不只看最近一家（M2 D2.2 修订）
"""
from sqlalchemy import Column, BigInteger, String, Integer, Text, DateTime, func, Index, ForeignKey
from sqlalchemy.orm import relationship
from app.db.base import Base


class TalentWorkExp(Base):
    __tablename__ = "talent_work_exp"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    profile_id = Column(BigInteger, ForeignKey("talent_profile.id"), nullable=False, index=True)
    company = Column(String(128), nullable=False)
    position = Column(String(128), nullable=True)
    industry = Column(String(64), nullable=True)
    start_month = Column(String(7), nullable=True)
    end_month = Column(String(7), nullable=True, comment="NULL = 至今")
    is_current = Column(Integer, nullable=False, default=0)
    description = Column(Text, nullable=True)
    sort_no = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    deleted_at = Column(DateTime, nullable=True)

    profile = relationship("TalentProfile", back_populates="work_experiences")

    __table_args__ = (Index("idx_twe_profile", "profile_id", "deleted_at"),)

    def __repr__(self):
        return f"<TalentWorkExp(id={self.id}, company={self.company})>"
