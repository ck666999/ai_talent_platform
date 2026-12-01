"""
知识库问答日志 - 对应 schema.sql kb_qa_log

用于 M3.4 未命中问题采集和 M3.7 验收：
    - hit: 是否命中高置信切片
    - confidence: 检索置信度
    - cited_chunk_ids: 引用的切片 ID 列表（JSON）
    - conflict: 是否检测到多文档冲突
    - model_version / prompt_version: 可追溯（M5.4 同一套追溯机制）
"""
from sqlalchemy import Column, BigInteger, Integer, String, Text, Boolean, Numeric, DateTime, func, Index
from app.db.base import Base


class KbQALog(Base):
    __tablename__ = "kb_qa_log"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    tenant_id = Column(BigInteger, nullable=False, default=1)
    user_id = Column(BigInteger, nullable=False, index=True)
    question = Column(Text, nullable=False)
    answer = Column(Text, nullable=True)
    hit = Column(Boolean, nullable=False, default=False, index=True, comment="是否命中高置信切片")
    confidence = Column(Numeric(4, 3), nullable=True, comment="检索置信度")
    cited_chunk_ids = Column(String(512), nullable=True, comment="引用的切片 ID 列表，逗号分隔")
    conflict = Column(Boolean, nullable=False, default=False, comment="是否检测到多文档冲突")
    model_version = Column(String(32), nullable=True)
    prompt_version = Column(String(16), nullable=True)
    latency_ms = Column(Integer, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False, index=True)

    __table_args__ = (
        Index("idx_kql_user", "user_id", "created_at"),
        Index("idx_kql_hit", "hit"),
    )
