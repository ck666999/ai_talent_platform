"""
token 黑名单 - 登出/刷新轮换后作废的 JWT（按 jti 记录）

用 MySQL 表而非 Redis：项目无 redis 依赖，登出频率低（每次登录一次写），
性能足够；TTL 由定期清理或 expire_at 条件查询兜底。
"""
from sqlalchemy import Column, String, Integer, DateTime, Index
from app.db.base import Base


class SysTokenBlacklist(Base):
    __tablename__ = "sys_token_blacklist"

    jti = Column(String(36), primary_key=True, comment="JWT ID")
    user_id = Column(Integer, nullable=True, index=True)
    expire_at = Column(DateTime, nullable=False, comment="token 原过期时间，过期后黑名单条目无意义可清理")
    created_at = Column(DateTime, nullable=False)

    def __repr__(self):
        return f"<SysTokenBlacklist(jti={self.jti})>"
