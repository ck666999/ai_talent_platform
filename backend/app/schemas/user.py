"""
用户 Schema - 对应接口契约 1.4-1.6 及 1.6.1
GET /users, POST /users, PUT /users/{id}, DELETE /users/{id}
"""
import re

from pydantic import BaseModel, Field, field_validator
from typing import Optional, List
from datetime import datetime


class RoleItem(BaseModel):
    code: str
    name: str


class UserItem(BaseModel):
    id: str
    username: str
    real_name: str
    phone: Optional[str] = None
    email: Optional[str] = None
    dept_id: Optional[str] = None
    dept_name: Optional[str] = None
    profile_id: Optional[str] = None        # 绑定的档案 id（用户-档案单向关联）
    profile_name: Optional[str] = None      # 绑定的档案姓名，便于列表展示
    roles: List[RoleItem] = []
    status: str
    last_login_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class UserListRequest(BaseModel):
    page: int = Field(1, ge=1)
    page_size: int = Field(20, ge=1, le=100)
    keyword: Optional[str] = Field(None, description="姓名或账号模糊")
    dept_id: Optional[str] = None
    role_code: Optional[str] = None
    status: Optional[str] = Field(None, description="active / disabled / locked")


class UserListResponse(BaseModel):
    code: int = 0
    message: str = "success"
    data: dict
    trace_id: Optional[str] = None


class UserCreateRequest(BaseModel):
    username: str = Field(..., min_length=4, max_length=64, description="唯一")
    real_name: str = Field(..., min_length=1, max_length=64)
    phone: Optional[str] = None
    email: Optional[str] = None
    dept_id: str
    profile_id: Optional[str] = Field(
        None, description="要绑定的档案 id；一个档案只能被一个账号绑定"
    )
    role_codes: List[str] = Field(..., min_length=1, description="至少 1 个")
    init_password: Optional[str] = Field(
        None, description="初始口令：≥8 位且同时包含字母和数字；不传则系统生成"
    )
    force_change_pwd: bool = True

    @field_validator("init_password")
    @classmethod
    def _check_password_strength(cls, v: Optional[str]):
        """口令强度校验（M1 安全基线）：≥8 位，至少含字母和数字各一个。"""
        if v is None:
            return v
        if len(v) < 8:
            raise ValueError("初始口令至少 8 位")
        if len(v) > 64:
            raise ValueError("初始口令不超过 64 位")
        if not re.search(r"[A-Za-z]", v) or not re.search(r"\d", v):
            raise ValueError("初始口令须同时包含字母和数字")
        return v


class UserCreateResponse(BaseModel):
    code: int = 0
    message: str = "success"
    data: dict
    trace_id: Optional[str] = None


class UserUpdateRequest(BaseModel):
    real_name: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    dept_id: Optional[str] = None
    profile_id: Optional[str] = Field(
        None, description="要绑定的档案 id；传 null 表示解绑。一个档案只能被一个账号绑定"
    )
    role_codes: Optional[List[str]] = None
    status: Optional[str] = Field(None, description="active / disabled / locked")


class UserUpdateResponse(BaseModel):
    code: int = 0
    message: str = "success"
    data: None = None
    trace_id: Optional[str] = None


class UserDeleteResponse(BaseModel):
    """DELETE /users/{id} 响应（契约 1.6.1）"""
    code: int = 0
    message: str = "success"
    data: Optional[dict] = None
    trace_id: Optional[str] = None