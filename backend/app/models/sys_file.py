"""
文件元数据模型 - 对应 schema.sql sys_file 表
"""
from sqlalchemy import Column, Integer, String, BigInteger, ForeignKey, DateTime, func
from sqlalchemy.orm import relationship
from app.db.base import Base


class SysFile(Base):
    __tablename__ = "sys_file"

    id = Column(Integer, primary_key=True, autoincrement=True)
    tenant_id = Column(Integer, default=1, nullable=False, index=True)
    biz_type = Column(String(32), nullable=False, comment="resume|kb_doc|cert|report")
    biz_id = Column(Integer, nullable=True, index=True)
    object_key = Column(String(512), nullable=False)
    file_name = Column(String(256), nullable=False)
    content_type = Column(String(128), nullable=True)
    size_bytes = Column(BigInteger, nullable=True)
    sha256 = Column(String(64), nullable=True)
    uploaded_by = Column(Integer, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    deleted_at = Column(DateTime, nullable=True)

    def __repr__(self):
        return f"<SysFile(id={self.id}, file_name={self.file_name})>"