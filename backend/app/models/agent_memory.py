"""长期记忆主表：MySQL 为事实主库，仅保存用户明确确认的内容。"""
from sqlalchemy import Column, BigInteger, Integer, String, Text, Numeric, DateTime, JSON, func, Index
from app.db.base import Base


class AgentMemory(Base):
    __tablename__ = "agent_memory"
    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    owner_user_id = Column(BigInteger, nullable=False, index=True)
    memory_type = Column(String(24), nullable=False, default="episodic")
    content = Column(Text, nullable=False)
    structured_data = Column(JSON, nullable=True)
    source_type = Column(String(24), nullable=False, default="user_explicit")
    source_id = Column(String(64), nullable=True)
    confidence = Column(Numeric(4, 3), nullable=False, default=1.0)
    scope_type = Column(String(16), nullable=False, default="self")
    dept_id = Column(BigInteger, nullable=True)
    status = Column(String(24), nullable=False, default="active")
    version = Column(Integer, nullable=False, default=1)
    expires_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)
    __table_args__ = (Index("idx_am_owner_status", "owner_user_id", "status"),)
