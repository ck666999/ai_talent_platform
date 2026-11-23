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
    user_id: Optional[str] = None
    user_name: Optional[str] = None
    user_role: Optional[str] = None
    action: str
    module: str
    target_type: Optional[str] = None
    target_id: Optional[str] = None
    result: str
    ip: Optional[str] = None
    ua: Optional[str] = None
    trace_id: Optional[str] = None

    model_config = {"from_attributes": True}


class LogListRequest(BaseModel):
    page: int = Field(1, ge=1)
    page_size: int = Field(20, ge=1, le=100)
    start_at: Optional[str] = None
    end_at: Optional[str] = None
    user_id: Optional[str] = None
    action: Optional[str] = None
    module: Optional[str] = None
    result: Optional[str] = None


class LogListResponse(BaseModel):
    code: int = 0
    message: str = "success"
    data: dict
    trace_id: Optional[str] = None