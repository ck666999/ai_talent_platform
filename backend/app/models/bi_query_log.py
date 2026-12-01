"""
BI 问数查询日志 - 对应 schema.sql bi_query_log

每条问数请求都落日志，记录问句、生成 SQL、注入的权限条件、返回行数、是否拒答。
一条硬要求（M4 链路）：生成的 SQL 与注入的权限条件必须一并记入日志。
"""
from sqlalchemy import Column, BigInteger, String, Text, Integer, Boolean, DateTime, func, Index
from app.db.base import Base


class BiQueryLog(Base):
    __tablename__ = "bi_query_log"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    user_id = Column(BigInteger, nullable=False, index=True)
    question = Column(Text, nullable=False)
    metric_codes = Column(String(256), nullable=True, comment="命中的指标编码，逗号分隔")
    generated_sql = Column(Text, nullable=True, comment="NL2SQL 生成的原始 SQL")
    final_sql = Column(Text, nullable=False, comment="注入权限与脱敏后最终执行的 SQL")
    injected_scope = Column(String(512), nullable=True, comment="注入的权限范围 JSON")
    row_count = Column(Integer, nullable=True, comment="返回行数")
    refused = Column(Boolean, nullable=False, default=False, comment="是否拒答")
    refuse_code = Column(String(32), nullable=True, comment="拒答原因码")
    latency_ms = Column(Integer, nullable=True)
    async_task_id = Column(BigInteger, nullable=True, comment="关联异步任务 ID")
    created_at = Column(DateTime, server_default=func.now(), nullable=False, index=True)

    __table_args__ = (
        Index("idx_bql_user", "user_id", "created_at"),
    )
