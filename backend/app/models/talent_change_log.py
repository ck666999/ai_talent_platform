"""
档案变更日志 - 对应 schema.sql talent_change_log
字段级 + 标签级都要记（M2 D3.3：只记字段变更会漏掉标签变化）
"""
from sqlalchemy import Column, BigInteger, String, Text, DateTime, func, Index
from app.db.base import Base


class TalentChangeLog(Base):
    __tablename__ = "talent_change_log"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    profile_id = Column(BigInteger, nullable=False)
    field_name = Column(String(64), nullable=False)
    old_value = Column(Text, nullable=True)
    new_value = Column(Text, nullable=True)
    source = Column(String(16), nullable=True, comment="manual|parse|tag_rule|tag_model")
    changed_by = Column(BigInteger, nullable=True)
    changed_at = Column(DateTime, server_default=func.now(), nullable=False)

    __table_args__ = (Index("idx_tcl_profile", "profile_id", "changed_at"),)
