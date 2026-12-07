"""记忆来源关系，支持追溯与撤销。"""
from sqlalchemy import Column, BigInteger, Integer, String, ForeignKey
from app.db.base import Base


class AgentMemorySource(Base):
    __tablename__ = "agent_memory_source"
    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    memory_id = Column(BigInteger, ForeignKey("agent_memory.id"), nullable=False, index=True)
    source_type = Column(String(24), nullable=False)
    source_id = Column(String(64), nullable=False)
