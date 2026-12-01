"""
技能 - 对应 schema.sql talent_skill
source: manual|rule|model，与标签的来源优先级口径一致（M2 D3.2）
"""
from sqlalchemy import Column, BigInteger, String, Numeric, DateTime, func, Index, ForeignKey
from sqlalchemy.orm import relationship
from app.db.base import Base


class TalentSkill(Base):
    __tablename__ = "talent_skill"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    profile_id = Column(BigInteger, ForeignKey("talent_profile.id"), nullable=False, index=True)
    skill_name = Column(String(64), nullable=False)
    level = Column(String(16), nullable=True, comment="beginner|proficient|expert")
    years = Column(Numeric(4, 1), nullable=True)
    source = Column(String(16), nullable=True, default="model")
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    deleted_at = Column(DateTime, nullable=True)

    profile = relationship("TalentProfile", back_populates="skills")

    __table_args__ = (Index("idx_ts_profile", "profile_id", "deleted_at"),)
