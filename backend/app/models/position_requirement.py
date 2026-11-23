"""
岗位能力要求 - 对应 schema.sql position_requirement
dim_code 六维：knowledge|analysis|communication|experience|potential|management
weight 之和不要求 100，计算时按实际总和归一（M6.2）
"""
from sqlalchemy import (
    Column, BigInteger, String, Numeric, ForeignKey, UniqueConstraint
)
from sqlalchemy.orm import relationship
from app.db.base import Base


class PositionRequirement(Base):
    __tablename__ = "position_requirement"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    position_id = Column(BigInteger, ForeignKey("position_model.id"), nullable=False, index=True)
    dim_code = Column(String(24), nullable=False)
    min_score = Column(Numeric(4, 2), nullable=True)
    expect_score = Column(Numeric(4, 2), nullable=False)
    weight = Column(Numeric(4, 2), nullable=False)

    position = relationship("PositionModel", back_populates="requirements")

    __table_args__ = (UniqueConstraint("position_id", "dim_code", name="uq_pr"),)
