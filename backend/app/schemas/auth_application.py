"""
权限申请单 Schema - M1 审批流
POST /auth-applications, GET /auth-applications, POST /auth-applications/{id}/approve|reject|cancel
"""
from pydantic import BaseModel, Field
from typing import List, Optional


class AuthApplyRequest(BaseModel):
    role_id: str = Field(..., description="目标角色 id")
    reason: str = Field(..., min_length=2, max_length=256, description="申请理由")


class AuthDecisionRequest(BaseModel):
    opinion: Optional[str] = Field(None, max_length=256, description="审批意见；驳回时必填")


class AuthApplicationItem(BaseModel):
    id: str
    applicantUserId: str
    applicantName: str
    requestRoleId: str
    requestRoleCode: str
    requestRoleName: str
    reason: str
    status: str
    approverName: Optional[str] = None
    opinion: Optional[str] = None
    decidedAt: Optional[str] = None
    createdAt: str


class AuthApplicationResponse(BaseModel):
    code: int = 0
    message: str = "success"
    data: dict
    trace_id: Optional[str] = None


class AuthApplicationListResponse(BaseModel):
    code: int = 0
    message: str = "success"
    data: dict
    trace_id: Optional[str] = None
