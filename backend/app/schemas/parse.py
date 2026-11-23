"""
M2 导入与解析 Schema - 对应接口契约 2.1-2.3
"""
from typing import Optional, List
from pydantic import BaseModel, Field


class RejectedFile(BaseModel):
    fileName: str
    reason: str
    message: str


class ImportResponseData(BaseModel):
    batchId: str
    taskId: Optional[str] = None
    accepted: int
    rejected: int
    rejectedList: List[RejectedFile] = Field(default_factory=list)


class FailedParseItem(BaseModel):
    fileName: str
    reasonCode: str
    message: str
    taskId: Optional[str] = None


class BatchStatusData(BaseModel):
    batchId: str
    batchName: Optional[str] = None
    status: str                       # pending|processing|completed|partial_failed
    total: int
    success: int
    pendingConfirm: int
    failed: int
    progress: float
    estimatedSecondsLeft: Optional[int] = None
    failedList: List[FailedParseItem] = Field(default_factory=list)


class ParseRetryResponseData(BaseModel):
    status: str
    retryCount: int
