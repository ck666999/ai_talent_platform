"""
操作日志 Schema - 对应接口契约 1.12
GET /logs
"""
from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime


class LogItem(BaseModel):
    id: str
    created_at: datetime
    user_id: str | None = None
    user_name: str | None = None
    user_role: str | None = None
    action: str
    module: str
    target_type: str | None = None
    target_id: str | None = None
    result: str
    ip: str | None = None
    ua: str | None = None
    trace_id: str | None = None

    model_config = {"from_attributes": True}


class LogListRequest(BaseModel):
    page: int = Field(1, ge=1)
    page_size: int = Field(20, ge=1, le=100)
    start_at: str | None = None
    end_at: str | None = None
    user_id: str | None = None
    action: str | None = None
    module: str | None = None
    result: str | None = None


class LogListResponse(BaseModel):
    code: int = 0
    message: str = "success"
    data: dict
    trace_id: str | None = None