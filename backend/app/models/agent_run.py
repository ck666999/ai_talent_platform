"""受控 Agent 运行轨迹：规划、工具观察与最终结果持久化。"""
from sqlalchemy import Column, BigInteger, String, Integer, Text, DateTime, JSON, func
from app.db.base import Base


class AgentRun(Base):
    __tablename__ = "agent_run"
    id = Column(BigInteger, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, nullable=False, index=True)
    question = Column(Text, nullable=False)
    status = Column(String(24), nullable=False, default="running")
    answer = Column(Text, nullable=True)
    plan = Column(JSON, nullable=True)
    error = Column(String(512), nullable=True)
    model_version = Column(String(64), nullable=True)
    latency_ms = Column(Integer, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    finished_at = Column(DateTime, nullable=True)
