"""
查重判定记录 - 对应 schema.sql talent_duplicate_log
channel: phone|name_company|vector；decision: merge|keep_both|not_duplicate
「忽略并标记非重复」后两人不再互相提示（M2 D4.1）
"""
from sqlalchemy import Column, BigInteger, String, Numeric, DateTime, func, Index
from app.db.base import Base


class TalentDuplicateLog(Base):
    __tablename__ = "talent_duplicate_log"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    profile_a = Column(BigInteger, nullable=False)
    profile_b = Column(BigInteger, nullable=False)
    channel = Column(String(16), nullable=False)
    similarity = Column(Numeric(4, 3), nullable=True)
    decision = Column(String(16), nullable=False, comment="merge|keep_both|not_duplicate")
    decided_by = Column(BigInteger, nullable=True)
    decided_at = Column(DateTime, server_default=func.now(), nullable=False)

    __table_args__ = (Index("idx_tdl_ab", "profile_a", "profile_b"),)
