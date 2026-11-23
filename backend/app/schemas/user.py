"""
用户 Schema - 对应接口契约 1.4-1.6
GET /users, POST /users, PUT /users/{id}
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
    phone: str | None = None
    email: str | None = None
    dept_id: str | None = None
    dept_name: str | None = None
    roles: List[RoleItem] = []
    status: str
    last_login_at: datetime | None = None

    model_config = {"from_attributes": True}


class UserListRequest(BaseModel):
    page: int = Field(1, ge=1)
    page_size: int = Field(20, ge=1, le=100)
    keyword: str | None = Field(None, description="姓名或账号模糊")
    dept_id: str | None = None
    role_code: str | None = None
    status: str | None = Field(None, description="active / disabled / locked")


class UserListResponse(BaseModel):
    code: int = 0
    message: str = "success"
    data: dict
    trace_id: str | None = None


class UserCreateRequest(BaseModel):
    username: str = Field(..., min_length=4, max_length=64, description="唯一")
    real_name: str = Field(..., min_length=1, max_length=64)
    phone: str | None = None
    email: str | None = None
    dept_id: str
    role_codes: List[str] = Field(..., min_length=1, description="至少 1 个")
    init_password: str | None = Field(
        None, description="初始口令：≥8 位且同时包含字母和数字；不传则系统生成"
    )
    force_change_pwd: bool = True

    @field_validator("init_password")
    @classmethod
    def _check_password_strength(cls, v: str | None):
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
    trace_id: str | None = None


class UserUpdateRequest(BaseModel):
    real_name: str | None = None
    phone: str | None = None
    email: str | None = None
    dept_id: str | None = None
    role_codes: List[str] | None = None
    status: str | None = Field(None, description="active / disabled / locked")


class UserUpdateResponse(BaseModel):
    code: int = 0
    message: str = "success"
    data: None = None
    trace_id: str | None = None