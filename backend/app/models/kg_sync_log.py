"""图谱同步批次日志，支持重跑与审计。"""
from sqlalchemy import Column, BigInteger, String, Integer, DateTime, func
from app.db.base import Base


class KgSyncLog(Base):
    __tablename__ = "kg_sync_log"
    id = Column(BigInteger, primary_key=True, autoincrement=True)
    mode = Column(String(16), nullable=False)
    status = Column(String(16), nullable=False)
    entity_count = Column(Integer, nullable=False, default=0)
    relation_count = Column(Integer, nullable=False, default=0)
    message = Column(String(512), nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
