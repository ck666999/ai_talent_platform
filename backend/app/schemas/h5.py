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