"""
BI 报告记录 - 对应 schema.sql bi_report

每次生成月报落一条记录，content 为报告内容 JSON，file_id 关联导出文件。
"""
from sqlalchemy import Column, BigInteger, String, Text, DateTime, func, Index
from app.db.base import Base


class BiReport(Base):
    __tablename__ = "bi_report"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    template_id = Column(BigInteger, nullable=True, comment="关联 bi_report_template.id")
    period = Column(String(7), nullable=False, index=True, comment="报告期间，如 2026-11")
    content = Column(Text, nullable=False, comment="报告内容 JSON")
    file_id = Column(BigInteger, nullable=True, comment="关联 sys_file.id，导出文件")
    generated_by = Column(BigInteger, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("idx_br_period", "period"),
    )
