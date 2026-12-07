"""Agent 单次规划/工具调用记录，不保存模型原始提示词。"""
from sqlalchemy import Column, BigInteger, String, Integer, Text, DateTime, JSON, func, ForeignKey
from app.db.base import Base


class AgentStep(Base):
    __tablename__ = "agent_step"
    id = Column(BigInteger, primary_key=True, autoincrement=True)
    run_id = Column(BigInteger, ForeignKey("agent_run.id"), nullable=False, index=True)
    seq = Column(Integer, nullable=False)
    kind = Column(String(24), nullable=False, comment="plan|tool|summary|error")
    tool_name = Column(String(64), nullable=True)
    args = Column(JSON, nullable=True)
    status = Column(String(24), nullable=True)
    observation = Column(Text, nullable=True)
    latency_ms = Column(Integer, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
