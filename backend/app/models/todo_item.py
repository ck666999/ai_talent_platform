"""
统一待办 - 对应 schema.sql todo_item（M8.2）

设计要点（M8.2 方案 A：所有模块待办进同一张表）：
    - UNIQUE(source, biz_type, biz_id) 是幂等根基：同一业务对象只产生一条待办，
      各模块写入路径不需要感知待办是否存在，重复同步也不会堆积。
    - due_at 在「同步落库时」按来源规则算好，查询只需比较时间，
      不把「24h / 48h」的判定散落到查询逻辑里（避免两处规则漂移）。
    - handled_by = 0 表示「系统自动关闭」（业务对象已消失），
      与人工处理（handled_by = 真实用户 id）区分开，便于排查。
"""
from sqlalchemy import (
    Column, BigInteger, String, SmallInteger, DateTime, func, UniqueConstraint, Index,
)
from app.db.base import Base


class TodoItem(Base):
    __tablename__ = "todo_item"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    tenant_id = Column(BigInteger, nullable=False, default=1)

    # 来源模块：m1_perm|m2_file|m3_kb|m5_exam|m6_match|m7_orch
    source = Column(String(16), nullable=False)
    biz_type = Column(String(32), nullable=False)
    biz_id = Column(BigInteger, nullable=False)

    title = Column(String(256), nullable=False)
    profile_id = Column(BigInteger, nullable=True)
    dept_id = Column(BigInteger, nullable=True)

    urgency = Column(SmallInteger, nullable=False, default=3, comment="1 最高 3 常规")
    due_at = Column(DateTime, nullable=True, comment="逾期判定基准；为空表示不设硬性逾期")

    handled_at = Column(DateTime, nullable=True)
    handled_by = Column(BigInteger, nullable=True, comment="0 = 系统自动关闭")

    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("source", "biz_type", "biz_id", name="uq_todo"),
        Index("idx_ti_open", "dept_id", "due_at"),
    )
