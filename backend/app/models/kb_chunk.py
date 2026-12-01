"""
知识库切片 - 对应 schema.sql kb_chunk

切片规则（M3.5）：
    - 支持 PDF / Word / TXT / Markdown
    - 按章节标题层级切分，超长章节按段落二次切
    - 单块 300~600 字，重叠 50 字
    - 每个切片保留「文档标题 + 章节路径」元数据（chapter_path，如：考勤管理办法 > 第四章 > 4.2 年假）
    - 向量数据仅存储在 Milvus（vector_id 关联），MySQL 不存 embedding 向量
"""
from sqlalchemy import Column, BigInteger, Integer, String, Text, DateTime, func, Index
from app.db.base import Base


class KbChunk(Base):
    __tablename__ = "kb_chunk"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    version_id = Column(BigInteger, nullable=False, index=True, comment="关联 kb_doc_version.id")
    seq = Column(Integer, nullable=False, comment="在版本内的切片顺序")
    chapter_path = Column(String(512), nullable=False, comment="章节层级路径，如 考勤办法>第四章>4.2")
    chunk_type = Column(String(16), nullable=False, default="clause",
                        comment="clause|paragraph")
    content = Column(Text, nullable=False, comment="切片文本内容")
    token_count = Column(Integer, nullable=True, comment="Token 计数")
    page_no = Column(Integer, nullable=True, comment="PDF 页号")
    vector_id = Column(String(64), nullable=True, comment="Milvus 向量 ID")
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("idx_kc_ver", "version_id", "seq"),
    )
