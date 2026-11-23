"""
导出 Schema - 对应接口契约 1.14-1.17
POST /export/prepare, POST /talent/export, GET /exports/{id}, POST /logs/export
"""
from pydantic import BaseModel, Field
from typing import Optional, Dict, Any
from datetime import datetime


class ExportPrepareRequest(BaseModel):
    export_type: str = Field(..., description="talent|log|report|match_result")
    query_params: Dict[str, Any] = {}


class ExportPrepareResponse(BaseModel):
    code: int = 0
    message: str = "success"
    data: dict
    trace_id: Optional[str] = None


class TalentExportRequest(BaseModel):
    confirm_token: str
    query_params: Dict[str, Any] = {}


class TalentExportResponse(BaseModel):
    code: int = 0
    message: str = "success"
    data: dict
    trace_id: Optional[str] = None


class ExportStatusResponse(BaseModel):
    code: int = 0
    message: str = "success"
    data: dict
    trace_id: Optional[str] = None


class LogsExportRequest(BaseModel):
    confirm_token: str
    query_params: Dict[str, Any] = {}


class LogsExportResponse(BaseModel):
    code: int = 0
    message: str = "success"
    data: dict
    trace_id: Optional[str] = None