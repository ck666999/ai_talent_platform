"""
编排节点执行记录 - 对应 schema.sql orch_node

M7.3-附：失败从「失败节点」续跑，已完成节点结果保留，不全量重来。
每个节点的 output_summary 就是续跑时复用的缓存——续跑不是重算，是跳过 success 节点。
M7.5-附：任务详情要展示节点执行轨迹与输出摘要，否则人工确认成了盲点通过。
"""
from sqlalchemy import Column, BigInteger, Integer, String, JSON, DateTime, UniqueConstraint, Index
from app.db.base import Base


class OrchNode(Base):
    __tablename__ = "orch_node"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    task_id = Column(BigInteger, nullable=False, index=True)
    node_key = Column(String(32), nullable=False, comment="节点编码，如 check_profile / match_position")
    seq = Column(Integer, nullable=False, comment="节点顺序，从 1 开始")
    status = Column(String(16), nullable=False, default="pending",
                    comment="pending|running|success|failed|skipped")
    output_summary = Column(JSON, nullable=True, comment="输出摘要，续跑时复用")
    error_msg = Column(String(512), nullable=True)
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)
    cost_ms = Column(Integer, nullable=True)

    __table_args__ = (
        UniqueConstraint("task_id", "node_key", name="uq_on"),
        Index("idx_on_task", "task_id", "seq"),
    )
