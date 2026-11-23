"""
档案文件关联 - 对应 schema.sql talent_file
source: batch（HR 批量导入）| self（候选人/员工自助上传）——M2 D1.1
"""
from sqlalchemy import Column, BigInteger, String, DateTime, func, Index
from app.db.base import Base


class TalentFile(Base):
    __tablename__ = "talent_file"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    profile_id = Column(BigInteger, nullable=True, index=True)
    file_id = Column(BigInteger, nullable=False, comment="sys_file.id")
    file_type = Column(String(16), nullable=False, comment="pdf|docx|doc|jpg|png")
    source = Column(String(16), nullable=False, default="batch", comment="batch|self")
    parse_status = Column(String(16), nullable=False, default="pending")
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    __table_args__ = (Index("idx_tf_profile", "profile_id"),)
