"""
知识库文档 - 对应 schema.sql kb_document

M3 尚未开发，此处先建只读模型：M8 全局搜索要覆盖「制度」这一类（M8.3）。
access_level 三档（public|internal|restricted）是搜索权限过滤的唯一依据，
不能靠 title 里的关键词猜，也不能「先全查再过滤」。
"""
from sqlalchemy import Column, BigInteger, String, DateTime, func
from app.db.base import Base


class KbDocument(Base):
    __tablename__ = "kb_document"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    tenant_id = Column(BigInteger, nullable=False, default=1)
    title = Column(String(256), nullable=False)
    category = Column(String(32), nullable=False, comment="hr_policy|process|regulation|manual")
    access_level = Column(String(16), nullable=False, default="internal",
                          comment="public|internal|restricted")
    current_version_id = Column(BigInteger, nullable=True)
    status = Column(String(16), nullable=False, default="active")
    created_by = Column(BigInteger, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)
    deleted_at = Column(DateTime, nullable=True)
