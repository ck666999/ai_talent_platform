"""
认证 Schema - 对应接口契约 1.1-1.3
POST /auth/login, POST /auth/refresh, POST /auth/logout
"""
from pydantic import BaseModel, Field
from datetime import datetime
from typing import Any, Optional


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64, description="账号")
    password: str = Field(..., min_length=6, max_length=128, description="密码（前端不明文存储）")


class LoginUserOut(BaseModel):
    id: str
    name: str
    username: str
    role_code: str
    role_name: str
    dept_id: Optional[str] = None
    dept_name: Optional[str] = None
    data_scope: Optional[str] = None
    perms: list[str] = []

    model_config = {"from_attributes": True}


class LoginResponse(BaseModel):
    code: int = 0
    message: str = "success"
    data: dict
    trace_id: Optional[str] = None


class RefreshRequest(BaseModel):
    refresh_token: str


class RefreshResponse(BaseModel):
    code: int = 0
    message: str = "success"
    data: dict
    trace_id: Optional[str] = None


class LogoutRequest(BaseModel):
    pass


class LogoutResponse(BaseModel):
    code: int = 0
    message: str = "success"
    data: None = None
    trace_id: Optional[str] = None