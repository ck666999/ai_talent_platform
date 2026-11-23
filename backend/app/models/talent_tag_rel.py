"""
档案-标签关联 - 对应 schema.sql talent_tag_rel
关键：locked=1 表示人工修正过，自动重算不得覆盖（M2 D3.2 优先级最高）
"""
from sqlalchemy import (
    Column, BigInteger, String, Numeric, Integer, DateTime, func, UniqueConstraint, Index, ForeignKey
)
from sqlalchemy.orm import relationship
from app.db.base import Base


class TalentTagRel(Base):
    __tablename__ = "talent_tag_rel"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    profile_id = Column(BigInteger, ForeignKey("talent_profile.id"), nullable=False, index=True)
    tag_id = Column(BigInteger, ForeignKey("talent_tag.id"), nullable=False, index=True)
    source = Column(String(16), nullable=False, default="rule", comment="manual|rule|model")
    confidence = Column(Numeric(4, 3), nullable=True)
    locked = Column(Integer, nullable=False, default=0, comment="人工修正后锁定")
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    profile = relationship("TalentProfile", back_populates="tag_rels")

    __table_args__ = (
        UniqueConstraint("profile_id", "tag_id", name="uq_ttr"),
        Index("idx_ttr_tag", "tag_id"),
    )
