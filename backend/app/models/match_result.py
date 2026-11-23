"""
匹配结果 - 对应 schema.sql match_result
同岗位同人只保留一条当前结果（uq_mr_pos_profile），重算走 UPSERT
硬性不通过者不写本表，只在计算响应里进 excluded
"""
from sqlalchemy import (
    Column, BigInteger, String, Numeric, Date, Integer, JSON, DateTime,
    func, UniqueConstraint, Index
)
from app.db.base import Base


class MatchResult(Base):
    __tablename__ = "match_result"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    position_id = Column(BigInteger, nullable=False)
    profile_id = Column(BigInteger, nullable=False)
    hard_pass = Column(Integer, nullable=False, default=1)
    hard_fail_reason = Column(String(256), nullable=True)

    ability_score = Column(Numeric(5, 2), nullable=True)
    skill_bonus = Column(Numeric(4, 1), nullable=True)
    total_score = Column(Numeric(5, 2), nullable=True)
    grade_band = Column(String(16), nullable=True, comment="high|medium|normal|low")

    breakdown = Column(JSON, nullable=True, comment="逐维得分与贡献，可手算复现")
    weight_version = Column(String(16), nullable=True)
    data_as_of = Column(Date, nullable=True, comment="能力数据日期，用于数据陈旧提示")
    computed_at = Column(DateTime, server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("position_id", "profile_id", name="uq_mr_pos_profile"),
        Index("idx_mr_pos", "position_id", "computed_at"),
        Index("idx_mr_prof", "profile_id"),
    )
