"""MySQL 关系型知识图谱实体；业务表仍是事实主库。"""
from sqlalchemy import Column, BigInteger, Integer, String, DateTime, JSON, func, Index, UniqueConstraint
from app.db.base import Base


class KgEntity(Base):
    __tablename__ = "kg_entity"
    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    entity_type = Column(String(32), nullable=False)
    biz_id = Column(BigInteger, nullable=False)
    name = Column(String(256), nullable=False)
    aliases = Column(JSON, nullable=True)
    properties = Column(JSON, nullable=True)
    tenant_id = Column(BigInteger, nullable=False, default=1)
    dept_id = Column(BigInteger, nullable=True, index=True)
    source_table = Column(String(64), nullable=False)
    source_id = Column(BigInteger, nullable=False)
    version = Column(Integer, nullable=False, default=1)
    status = Column(String(16), nullable=False, default="active")
    valid_to = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)
    __table_args__ = (UniqueConstraint("entity_type", "biz_id", name="uq_kg_entity_biz"),)
