"""
导出任务模型 - 对应 schema.sql sys_export_task 表
M1.4 五类出口之"导出"：二次确认 + 字段范围留痕 + 异步生成
"""
from sqlalchemy import Column, Integer, String, ForeignKey, DateTime, func, JSON, BigInteger
from sqlalchemy.orm import relationship
from app.db.base import Base


class SysExportTask(Base):
    __tablename__ = "sys_export_task"

    id = Column(Integer, primary_key=True, autoincrement=True)
    tenant_id = Column(Integer, default=1, nullable=False, index=True)
    export_type = Column(String(32), nullable=False, comment="talent|log|report|match_result")
    query_params = Column(JSON, nullable=False, comment="原始筛选条件（用于复现与审计）")
    field_scope = Column(JSON, nullable=False, comment="实际导出字段清单（脱敏后的字段名）")
    row_count = Column(Integer, nullable=True)
    file_id = Column(Integer, ForeignKey("sys_file.id"), nullable=True, comment="生成后指向 sys_file")
    confirm_token = Column(String(64), nullable=True, index=True, comment="二次确认凭证")
    status = Column(String(16), default="pending", nullable=False, comment="pending|running|done|failed|expired")
    expire_at = Column(DateTime, nullable=False, index=True)
    last_error = Column(String(512), nullable=True)
    created_by = Column(Integer, nullable=False)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    finished_at = Column(DateTime, nullable=True)

    def __repr__(self):
        return f"<SysExportTask(id={self.id}, export_type={self.export_type}, status={self.status})>"