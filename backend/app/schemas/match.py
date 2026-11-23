"""
M6 匹配 / 缺口 / 培训 Schema - 对应接口契约 3.5-3.9
"""
from typing import Optional, List
from pydantic import BaseModel, Field


# ---------- 3.5 计算 ----------
class MatchComputeRequest(BaseModel):
    positionId: str
    profileIds: Optional[List[str]] = None
    async_: bool = Field(False, alias="async")
    limit: int = Field(200, ge=1, le=1000, description="未指定 profileIds 时最多算多少人")

    model_config = {"populate_by_name": True}


# ---------- 3.8 缺口 ----------
class GapQuery(BaseModel):
    view: str = Field(..., description="self|team|org")
    profileId: Optional[str] = None
    deptId: Optional[str] = None
    positionId: Optional[str] = None


# ---------- 3.9 培训记录 ----------
class TrainingRecordCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=256)
    provider: Optional[str] = None
    startDate: Optional[str] = None
    endDate: Optional[str] = None
    hours: Optional[float] = Field(None, ge=0, le=9999)
    certFileId: Optional[str] = None
    dimCode: Optional[str] = None


class TrainingRecordConfirm(BaseModel):
    status: str = Field(..., description="active|revoked")
