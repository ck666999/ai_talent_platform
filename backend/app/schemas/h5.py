"""
候选人临时链接 Schema - 对应接口契约 1.13
POST /h5/token
"""
from pydantic import BaseModel, ConfigDict, Field
from typing import Optional


class H5TokenRequest(BaseModel):
    # 契约 1.13 的请求体是 camelCase（inviteToken/smsCode），内部变量用 snake_case；
    # populate_by_name 允许两种写法都收，前端与契约文档对齐。
    model_config = ConfigDict(populate_by_name=True)

    invite_token: str = Field(..., alias="inviteToken", description="HR 发的链接凭证，在 URL 里")
    phone: str = Field(..., description="手机号")
    sms_code: str = Field(..., alias="smsCode", description="验证码")


class H5SmsSendRequest(BaseModel):
    """候选人 H5 点「获取验证码」的请求体。"""
    model_config = ConfigDict(populate_by_name=True)

    invite_token: str = Field(..., alias="inviteToken", description="HR 发的链接凭证")
    phone: str = Field(..., pattern=r"^1[3-9]\d{9}$", description="邀请绑定的手机号")


class InviteCreateRequest(BaseModel):
    """HR 创建/重发候选人邀请链接。契约 1.13：链接 7 天有效、一次性使用。"""
    purpose: str = Field(
        "fill_profile",
        description="fill_profile=补录档案 | upload_resume=自助传简历",
    )


class H5FillBasic(BaseModel):
    """
    H5 候选人自助补录·基本信息。刻意不含 phone / 身份证 / 住址明细：
    手机号是邀请凭证（改了就无法再验同一链接），其余敏感字段只在 PC 端维护。
    """
    email: Optional[str] = None
    city: Optional[str] = None
    gender: Optional[str] = None
    birthMonth: Optional[str] = None
    highestEdu: Optional[str] = None
    major: Optional[str] = None
    gradMonth: Optional[str] = None


class H5FillWork(BaseModel):
    """H5 候选人自助补录·工作背景（L2 关键字段开放）。"""
    latestCompany: Optional[str] = None
    latestPosition: Optional[str] = None
    workYears: Optional[str] = None
    industry: Optional[str] = None


class H5FillExpectation(BaseModel):
    """H5 候选人自助补录·求职期望（不含薪资，避免候选人端暴露薪酬口径）。"""
    position: Optional[str] = None
    city: Optional[str] = None
    availableDate: Optional[str] = None


class H5FillRequest(BaseModel):
    """
    H5 候选人自助补录请求。只提交变更字段（exclude_unset），服务端再做白名单过滤。
    """
    model_config = ConfigDict(populate_by_name=True)

    basic: Optional[H5FillBasic] = None
    work: Optional[H5FillWork] = None
    expectation: Optional[H5FillExpectation] = None


class H5TokenResponse(BaseModel):
    code: int = 0
    message: str = "success"
    data: dict
    trace_id: Optional[str] = None


class ApiResponse(BaseModel):
    """与其它模块一致的统一响应体（候选人端也用同一外壳）"""
    code: int = 0
    message: str = "success"
    data: Optional[dict] = None
    traceId: Optional[str] = None