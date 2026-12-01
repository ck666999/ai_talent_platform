"""
知识库文档版本 - 对应 schema.sql kb_doc_version

版本管理规则（M3.1）：
    - 新版上传后旧版自动下架（status=archived），检索只命中当前有效版（status=active）
    - 历史版本不删除，保留可追溯
    - file_id 关联 sys_file 表的文件存储记录
"""
from sqlalchemy import Column, BigInteger, Integer, String, DateTime, func, UniqueConstraint
from app.db.base import Base


class KbDocVersion(Base):
    __tablename__ = "kb_doc_version"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    doc_id = Column(BigInteger, nullable=False, index=True)
    version_no = Column(Integer, nullable=False, comment="版本号，从 1 开始递增")
    file_id = Column(BigInteger, nullable=False, comment="关联 sys_file.id")
    status = Column(String(16), nullable=False, default="processing",
                    comment="processing|active|archived")
    chunk_count = Column(Integer, nullable=True, comment="该版本切片数量")
    processed_at = Column(DateTime, nullable=True, comment="切片完成时间")
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("doc_id", "version_no", name="uq_kdv"),
    )
