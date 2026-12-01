"""
标签定义 - 对应 schema.sql talent_tag
rule_expr 示例：work_years>=5（规则推导，优先级低于人工锁定）
"""
from sqlalchemy import Column, BigInteger, String, Integer, DateTime, func, Index, Text, ForeignKey
from sqlalchemy.orm import relationship
from app.db.base import Base


class TalentTag(Base):
    __tablename__ = "talent_tag"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    category_id = Column(BigInteger, ForeignKey("talent_tag_category.id"), nullable=False, index=True)
    code = Column(String(64), nullable=False, unique=True)
    name = Column(String(64), nullable=False)
    rule_expr = Column(String(1024), nullable=True, comment="如 work_years>=5")
    enabled = Column(Integer, nullable=False, default=1)
    sort_no = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    category = relationship("TalentTagCategory", back_populates="tags")

    __table_args__ = (Index("idx_tt_cat", "category_id"),)
