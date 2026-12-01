"""
幂等键快照表 - 重复提交返回首次响应

key 由前端 axios 生成（Idempotency-Key 请求头，UUID），主键唯一。
"""
from sqlalchemy import Column, String, Integer, DateTime, JSON
from app.db.base import Base


class SysIdempotency(Base):
    __tablename__ = "sys_idempotency"

    key = Column(String(64), primary_key=True, comment="Idempotency-Key")
    user_id = Column(Integer, nullable=True, index=True)
    endpoint = Column(String(128), nullable=False, comment="接口标识，如 talent.merge")
    response = Column(JSON, nullable=False, comment="首次响应快照")
    expire_at = Column(DateTime, nullable=False, index=True)
    created_at = Column(DateTime, nullable=False)

    def __repr__(self):
        return f"<SysIdempotency(key={self.key}, endpoint={self.endpoint})>"
