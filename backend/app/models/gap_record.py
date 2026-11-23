"""
缺口记录 - 对应 schema.sql gap_record
delta = expect - actual；分级左闭右开（M6.4）：
    <0.3 none | [0.3,0.8) slight | [0.8,1.5) obvious | >=1.5 severe
"""
from sqlalchemy import Column, BigInteger, String, Numeric, DateTime, func, Index
from app.db.base import Base


class GapRecord(Base):
    __tablename__ = "gap_record"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    profile_id = Column(BigInteger, nullable=False)
    position_id = Column(BigInteger, nullable=True)
    dim_code = Column(String(24), nullable=False)
    expect_score = Column(Numeric(4, 2), nullable=True)
    actual_score = Column(Numeric(4, 2), nullable=True)
    delta = Column(Numeric(4, 2), nullable=True)
    level = Column(String(16), nullable=False, comment="none|slight|obvious|severe")
    computed_at = Column(DateTime, server_default=func.now(), nullable=False)

    __table_args__ = (Index("idx_gr_profile", "profile_id", "computed_at"),)
