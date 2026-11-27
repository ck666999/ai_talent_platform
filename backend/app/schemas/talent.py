"""
M2 档案 Schema - 对应接口契约 2.4-2.8、2.12-2.14
响应体 data 结构随角色动态裁剪，故用 dict 承载，避免 Pydantic 把「不存在的字段」补成 null
"""
from typing import Optional, List, Union
from pydantic import BaseModel, Field


# ---------- 通用响应 ----------
class ApiResponse(BaseModel):
    code: int = 0
    message: str = "success"
    data: Optional[Union[dict, list]] = None
    traceId: Optional[str] = None


# ---------- 2.4 列表 ----------
class TalentListQuery(BaseModel):
    page: int = Field(1, ge=1)
    pageSize: int = Field(20, ge=1, le=100)
    subjectType: Optional[str] = None
    status: Optional[str] = None
    deptId: Optional[str] = None
    keyword: Optional[str] = None
    batchName: Optional[str] = None
    edu: Optional[str] = None


# ---------- 2.6 更新 ----------
class BasicPatch(BaseModel):
    phone: Optional[str] = None
    email: Optional[str] = None
    city: Optional[str] = None
    gender: Optional[str] = None
    birthMonth: Optional[str] = None
    # L2 完整度字段：学历/毕业时间/专业，可编辑后由 compute_completeness 重算状态
    highestEdu: Optional[str] = None
    major: Optional[str] = None
    gradMonth: Optional[str] = None
    # 地址拆分字段（WRITABLE_FIELDS 已有，补齐入参映射）
    addressCity: Optional[str] = None
    addressDistrict: Optional[str] = None


class ExpectationPatch(BaseModel):
    position: Optional[str] = None
    city: Optional[str] = None
    salaryMin: Optional[str] = None
    salaryMax: Optional[str] = None
    availableDate: Optional[str] = None


class WorkPatch(BaseModel):
    latestCompany: Optional[str] = None
    latestPosition: Optional[str] = None
    workYears: Optional[str] = None
    industry: Optional[str] = None


class TalentUpdateRequest(BaseModel):
    version: int = Field(..., ge=0, description="乐观锁版本，不匹配返回 40904")
    basic: Optional[BasicPatch] = None
    expectation: Optional[ExpectationPatch] = None
    work: Optional[WorkPatch] = None
    remark: Optional[str] = None


# ---------- 2.7 确认低置信字段 ----------
class ConfirmFieldItem(BaseModel):
    name: str
    value: Optional[str] = None
    confirmed: bool = True


class TalentConfirmRequest(BaseModel):
    fields: List[ConfirmFieldItem] = Field(default_factory=list)
    acceptAllAbove: Optional[float] = Field(None, description="置信度 ≥ 该值则批量接受")


# ---------- 2.8 检索 ----------
class TalentSearchQuery(BaseModel):
    q: str = Field(..., min_length=1)
    mode: str = Field("hybrid", description="hybrid|field|semantic")
    city: Optional[str] = None
    edu: Optional[str] = None
    workYearsMin: Optional[float] = None
    workYearsMax: Optional[float] = None
    crossDept: bool = False
    page: int = Field(1, ge=1)
    pageSize: int = Field(20, ge=1, le=100)


# ---------- 2.14 档案问答 ----------
class TalentQaRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)
