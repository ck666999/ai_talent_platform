"""
知识库未命中问题 - 对应 schema.sql kb_miss_question

M8.2 对 M3 来源的规则是「按月聚合，不单条提醒」：
每人每月最多一条待办，biz_id 用 yyyymm（如 202611）而不是问题 id，
这样同月新增问题只更新标题里的计数，不会刷出 N 条待办。
"""
from sqlalchemy import Column, BigInteger, String, Text, Integer, DateTime, func
from app.db.base import Base


class KbMissQuestion(Base):
    __tablename__ = "kb_miss_question"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    question = Column(Text, nullable=False)
    normalized = Column(String(256), nullable=False, unique=True)
    hit_count = Column(Integer, nullable=False, default=1)
    first_at = Column(DateTime, server_default=func.now(), nullable=False)
    last_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)
    status = Column(String(16), nullable=False, default="open", comment="open|todo_doc|ignored|resolved")
    # 2026-12-07 补充入库闭环：记录补到哪份文档/版本、谁在何时补充
    resolved_doc_id = Column(BigInteger, nullable=True, comment="补充到的文档 id")
    resolved_version_id = Column(BigInteger, nullable=True, comment="补充到的版本 id")
    resolved_at = Column(DateTime, nullable=True, comment="补充完成时间")
    resolved_by = Column(BigInteger, nullable=True, comment="补充操作人")
    reopen_count = Column(Integer, nullable=False, default=0, comment="补充后再次未命中次数")
