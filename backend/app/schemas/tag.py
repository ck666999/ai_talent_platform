"""
M2 标签与查重 Schema - 对应接口契约 2.9-2.13、2.15-2.16
"""
from typing import Optional, List
from pydantic import BaseModel, Field


# ---------- 标签 ----------
class TagItem(BaseModel):
    code: str
    name: str
    enabled: bool = True
    usageCount: Optional[int] = None
    ruleExpr: Optional[str] = None


class TagCategoryOut(BaseModel):
    code: str
    name: str
    tags: List[TagItem] = Field(default_factory=list)


class TagCreateRequest(BaseModel):
    categoryCode: str = Field(..., description="basic|skill|industry|function|intent")
    code: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=1, max_length=64)
    ruleExpr: Optional[str] = Field(None, description="如 work_years>=5")


class TagAddItem(BaseModel):
    tagCode: str
    confidence: float = 1.0


class TagAdjustRequest(BaseModel):
    add: List[TagAddItem] = Field(default_factory=list)
    remove: List[str] = Field(default_factory=list)


# ---------- 查重 ----------
class DuplicateCheckRequest(BaseModel):
    profileId: Optional[str] = None
    phone: Optional[str] = None
    name: Optional[str] = None
    latestCompany: Optional[str] = None


class DuplicateCandidate(BaseModel):
    profileId: str
    name: str
    similarity: float
    reason: str


class DuplicateCheckData(BaseModel):
    level: str                        # strong|medium|weak|none
    channel: Optional[str] = None
    candidates: List[DuplicateCandidate] = Field(default_factory=list)


class MergeRequest(BaseModel):
    mainProfileId: str
    mergedProfileId: str
    fieldOverrides: Optional[dict] = Field(
        default=None, description="{字段名: 取值来源的 profileId}"
    )


class MergeUndoRequest(BaseModel):
    mainProfileId: str
