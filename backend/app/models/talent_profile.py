"""
人才档案主表 - 对应 schema.sql talent_profile
M2 的唯一数据源头：M4/M5/M6 全部依赖本表的字段与标签
"""
from sqlalchemy import (
    Column, Integer, BigInteger, String, Numeric, Date, DateTime, JSON, func, Index
)
from sqlalchemy.orm import relationship
from app.db.base import Base


class TalentProfile(Base):
    __tablename__ = "talent_profile"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    tenant_id = Column(BigInteger, nullable=False, default=1, index=True)

    # 主体类型：员工 / 候选人（M2 D1.2 同表 + 主体类型字段）
    subject_type = Column(String(16), nullable=False, comment="employee|candidate")
    # 六状态机（M2 D2.4）
    status = Column(
        String(24), nullable=False, default="pending_parse",
        comment="pending_parse|parsing|pending_confirm|active|incomplete|expired|merged|failed",
    )

    # ---------- L1 准入必填 ----------
    name = Column(String(64), nullable=False)
    phone = Column(String(32), nullable=True, index=True)
    email = Column(String(128), nullable=True, index=True)

    # ---------- 基本信息 ----------
    gender = Column(String(8), nullable=True)
    birth_month = Column(String(7), nullable=True, comment="YYYY-MM")
    city = Column(String(64), nullable=True)
    id_card_enc = Column(String(255), nullable=True, comment="AES-GCM 密文（base64）")

    # ---------- 教育 ----------
    highest_edu = Column(String(16), nullable=True)
    major = Column(String(128), nullable=True)
    grad_month = Column(String(7), nullable=True)

    # ---------- 工作（L2 可用必填；应届生豁免）----------
    has_work_exp = Column(Integer, nullable=False, default=1, comment="1=有 0=无（应届生）")
    work_years = Column(Numeric(4, 1), nullable=True)
    # M4 指标依赖：入职/离职日期。无这两列时，入职人数/流失率/期初期末等 7 个指标
    # 只能拒答（宁可拒答也不给错数），所以补齐并由 bi_service 按其计算。
    hire_date = Column(Date, nullable=True, comment="入职日期（加入本单位）")
    leave_date = Column(Date, nullable=True, comment="离职日期，NULL 表示在职")
    latest_company = Column(String(128), nullable=True)
    latest_position = Column(String(128), nullable=True)
    industry = Column(String(64), nullable=True)

    # ---------- 期望 ----------
    expect_position = Column(String(128), nullable=True)
    expect_city = Column(String(64), nullable=True)
    expect_salary_min = Column(Numeric(12, 2), nullable=True)
    expect_salary_max = Column(Numeric(12, 2), nullable=True)
    current_salary = Column(Numeric(12, 2), nullable=True)
    available_date = Column(Date, nullable=True)

    # ---------- 地址（脱敏：列表只到城市/区）----------
    address_city = Column(String(64), nullable=True)
    address_district = Column(String(64), nullable=True)
    address_detail_enc = Column(String(255), nullable=True)

    # ---------- 来源与质量 ----------
    source_batch = Column(String(64), nullable=True, comment="导入批次名（M2 D2.1）")
    source_path = Column(String(512), nullable=True, comment="原始相对路径")
    parse_confidence = Column(Numeric(4, 3), nullable=True, comment="整份解析置信度")
    data_completeness = Column(Numeric(4, 3), nullable=True, comment="完整度")
    field_confidence = Column(JSON, nullable=True, comment="字段级置信度，低置信标黄依据")
    dept_id = Column(BigInteger, nullable=True, index=True, comment="归属部门（员工必填）")
    vector_id = Column(String(64), nullable=True, comment="Milvus 向量 ID")

    # ---------- 并发与合并 ----------
    version = Column(Integer, nullable=False, default=0, comment="乐观锁")
    merged_into = Column(BigInteger, nullable=True, comment="被合并进的主档案 ID")
    merged_at = Column(DateTime, nullable=True, comment="合并时间（24h 撤销窗口）")

    # ---------- 审计 ----------
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)
    created_by = Column(BigInteger, nullable=True)
    updated_by = Column(BigInteger, nullable=True)
    deleted_at = Column(DateTime, nullable=True)

    # 关系
    work_experiences = relationship(
        "TalentWorkExp", back_populates="profile", cascade="all, delete-orphan"
    )
    educations = relationship("TalentEdu", back_populates="profile")
    skills = relationship("TalentSkill", back_populates="profile")
    tag_rels = relationship("TalentTagRel", back_populates="profile")

    __table_args__ = (
        Index("idx_tp_merged", "merged_into", "merged_at"),
    )

    def __repr__(self):
        return f"<TalentProfile(id={self.id}, name={self.name}, status={self.status})>"
