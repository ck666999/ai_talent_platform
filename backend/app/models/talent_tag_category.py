"""
标签类目 - 对应 schema.sql talent_tag_category
5 大类固定：basic|skill|industry|function|intent（M2 D3.1）
"""
from sqlalchemy import Column, BigInteger, String, Integer, DateTime, func
from sqlalchemy.orm import relationship
from app.db.base import Base


class TalentTagCategory(Base):
    __tablename__ = "talent_tag_category"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    code = Column(String(32), nullable=False, unique=True)
    name = Column(String(64), nullable=False)
    sort_no = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    tags = relationship("TalentTag", back_populates="category")
