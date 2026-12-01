"""
岗位模型 - 对应 schema.sql position_model
四层结构（M6.1）：基本信息 / 硬性门槛(hard_gates) / 能力要求(position_requirement) / 技能偏好(skill_prefs)
"""
from sqlalchemy import Column, BigInteger, String, Integer, Text, JSON, DateTime, func, Index
from sqlalchemy.orm import relationship
from app.db.base import Base


class PositionModel(Base):
    __tablename__ = "position_model"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    tenant_id = Column(BigInteger, nullable=False, default=1)
    name = Column(String(128), nullable=False)
    dept_id = Column(BigInteger, nullable=True, index=True)
    level = Column(String(16), nullable=True, comment="职级，如 P7")
    category = Column(String(32), nullable=False, comment="tech|sales|function|management")
    status = Column(String(16), nullable=False, default="draft",
                    comment="draft|reviewing|published|archived")

    jd_text = Column(Text, nullable=True)
    hard_gates = Column(JSON, nullable=True,
                        comment='{"edu","workYears","major","certs","certsHardEnabled"}')
    skill_prefs = Column(JSON, nullable=True, comment='{"skills":[],"city":""}')

    # 并发与版本：编辑权重后 weight_version +1，历史匹配保留旧版本号（契约 3.3）
    version = Column(Integer, nullable=False, default=0)
    weight_version = Column(String(16), nullable=False, default="v1")

    created_by = Column(BigInteger, nullable=True)
    published_by = Column(BigInteger, nullable=True)
    published_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)
    deleted_at = Column(DateTime, nullable=True)

    requirements = relationship(
        "PositionRequirement", back_populates="position", cascade="all, delete-orphan"
    )

    __table_args__ = (Index("idx_pm_dept", "dept_id", "deleted_at"),)

    def __repr__(self):
        return f"<PositionModel(id={self.id}, name={self.name}, status={self.status})>"
