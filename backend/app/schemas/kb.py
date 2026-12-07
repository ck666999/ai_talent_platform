"""M3 知识库补充入库请求模型（2026-12-07）。"""
from typing import Optional

from pydantic import BaseModel, Field


class FillMissRequest(BaseModel):
    """从未命中清单补充制度正文入库（方式 A：纯文本）。"""

    content: str = Field(..., min_length=20, description="HR 提供的制度正文，至少 20 字")
    category: str = Field("hr_policy", description="hr_policy|process|regulation|manual")
    accessLevel: str = Field("internal", description="public|internal|restricted")
    title: Optional[str] = Field(None, max_length=100, description="文档标题，缺省取问题前 30 字")
    mode: str = Field("new_doc", description="new_doc|link_existing（当前仅 new_doc）")
    docId: Optional[int] = Field(None, description="mode=link_existing 时的目标文档 id")
