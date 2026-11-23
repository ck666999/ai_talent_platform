"""
培训履历 - 对应 schema.sql training_record
M6.5 降级为「缺口展示 + 培训履历记录」：无课程库、无自动推荐
已校验学时与申报学时分开存（M6.7），报表不得混算
"""
from sqlalchemy import Column, BigInteger, String, Numeric, Date, DateTime, func, UniqueConstraint, Index
from app.db.base import Base


class TrainingRecord(Base):
    __tablename__ = "training_record"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    tenant_id = Column(BigInteger, nullable=False, default=1)
    profile_id = Column(BigInteger, nullable=False, index=True)

    name = Column(String(256), nullable=False)
    provider = Column(String(128), nullable=True)
    start_date = Column(Date, nullable=True)
    end_date = Column(Date, nullable=True)

    hours = Column(Numeric(5, 1), nullable=True, comment="申报学时（外链/线下）")
    verified_hours = Column(Numeric(5, 1), nullable=True, comment="已校验学时（内嵌播放器）")
    cert_file_id = Column(BigInteger, nullable=True)
    dim_code = Column(String(24), nullable=True, comment="对应能力维度，选填")

    status = Column(String(16), nullable=False, default="pending",
                    comment="pending|active|revoked")
    submitted_by = Column(BigInteger, nullable=True)
    confirmed_by = Column(BigInteger, nullable=True)
    confirmed_at = Column(DateTime, nullable=True)

    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("profile_id", "name", "start_date", name="uq_tr"),
        Index("idx_tr_profile", "profile_id"),
    )
