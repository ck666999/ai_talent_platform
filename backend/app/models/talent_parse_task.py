"""
解析任务 - 对应 schema.sql talent_parse_task
7 类失败原因码固定（M2 D2.4）：
format_unsupported | file_corrupted | file_encrypted | no_text
| ocr_failed | fields_missing | duplicate
"""
from sqlalchemy import Column, BigInteger, String, Numeric, SmallInteger, Integer, DateTime, func, Index
from app.db.base import Base


class TalentParseTask(Base):
    __tablename__ = "talent_parse_task"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    tenant_id = Column(BigInteger, nullable=False, default=1)
    batch_id = Column(String(32), nullable=False, index=True)
    file_id = Column(BigInteger, nullable=False)
    profile_id = Column(BigInteger, nullable=True)
    source_type = Column(String(16), nullable=True, comment="text|scan（分桶统计依据）")
    status = Column(String(16), nullable=False, default="pending",
                    comment="pending|parsing|success|failed")
    reason_code = Column(String(32), nullable=True)
    confidence = Column(Numeric(4, 3), nullable=True)
    retry_count = Column(SmallInteger, nullable=False, default=0)
    error_msg = Column(String(512), nullable=True)
    cost_ms = Column(Integer, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    __table_args__ = (Index("idx_tpt_status", "status", "updated_at"),)
