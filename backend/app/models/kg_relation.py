"""知识图谱关系，所有关系均可回溯业务来源。"""
from sqlalchemy import Column, BigInteger, Integer, String, Numeric, DateTime, ForeignKey, func, Index, UniqueConstraint
from app.db.base import Base


class KgRelation(Base):
    __tablename__ = "kg_relation"
    id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    from_entity_id = Column(BigInteger, ForeignKey("kg_entity.id"), nullable=False, index=True)
    relation_type = Column(String(32), nullable=False)
    to_entity_id = Column(BigInteger, ForeignKey("kg_entity.id"), nullable=False, index=True)
    weight = Column(Numeric(8, 4), nullable=True)
    confidence = Column(Numeric(4, 3), nullable=False, default=1.0)
    source_type = Column(String(24), nullable=False, default="rule")
    source_id = Column(BigInteger, nullable=False)
    review_status = Column(String(16), nullable=False, default="approved")
    valid_to = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    __table_args__ = (UniqueConstraint("from_entity_id", "relation_type", "to_entity_id", "source_id", name="uq_kg_relation"),)
