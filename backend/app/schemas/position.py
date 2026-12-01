"""
M6 岗位 Schema - 对应接口契约 3.1-3.4
"""
from typing import Optional, List
from pydantic import BaseModel, Field


class PositionRequirementItem(BaseModel):
    dimCode: str = Field(..., description="knowledge|analysis|communication|experience|potential|management")
    minScore: Optional[float] = Field(None, ge=0, le=5)
    expectScore: float = Field(..., gt=0, le=5)
    weight: float = Field(..., gt=0)


class HardGates(BaseModel):
    edu: Optional[str] = None
    workYears: Optional[float] = Field(None, ge=0)
    major: Optional[str] = None
    certs: List[str] = Field(default_factory=list)
    # 默认 False：证书不作为淘汰条件（M6.1）
    certsHardEnabled: bool = False


class SkillPrefs(BaseModel):
    skills: List[str] = Field(default_factory=list)
    city: Optional[str] = None


class PositionCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    deptId: Optional[str] = None
    level: Optional[str] = None
    category: str = Field(..., description="tech|sales|function|management")
    jdText: Optional[str] = None
    hardGates: Optional[HardGates] = None
    requirements: List[PositionRequirementItem] = Field(default_factory=list)
    skillPrefs: Optional[SkillPrefs] = None


class PositionUpdateRequest(BaseModel):
    version: int = Field(..., ge=0)
    name: Optional[str] = None
    deptId: Optional[str] = None
    level: Optional[str] = None
    category: Optional[str] = None
    jdText: Optional[str] = None
    hardGates: Optional[HardGates] = None
    requirements: Optional[List[PositionRequirementItem]] = None
    skillPrefs: Optional[SkillPrefs] = None
    status: Optional[str] = None
