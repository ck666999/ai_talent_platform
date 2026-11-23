"""
BI 报告模板 - 对应 schema.sql bi_report_template

月报基线（M4.4）：固定模板管理 + 一键生成。metric_codes 为模板包含的指标编码列表，
layout 为图表布局配置（JSON）。
"""
from sqlalchemy import Column, BigInteger, String, Text, DateTime, func
from app.db.base import Base


class BiReportTemplate(Base):
    __tablename__ = "bi_report_template"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    name = Column(String(128), nullable=False, comment="模板名称，如 11 月人力月报")
    metric_codes = Column(String(512), nullable=False, comment="模板包含的指标编码，逗号分隔")
    layout = Column(Text, nullable=True, comment="图表布局配置 JSON")
    created_by = Column(BigInteger, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)
