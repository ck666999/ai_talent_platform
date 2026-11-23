"""
部门 Schema - 对应接口契约 1.9-1.12
GET /depts/tree, POST /depts, PUT /depts/{id}, DELETE /depts/{id}
"""
from pydantic import BaseModel, Field
from typing import List, Optional


class DeptTreeItem(BaseModel):
    id: str
    name: str
    parent_id: Optional[str] = None
    path: str
    headcount: int
    children: List["DeptTreeItem"] = []


DeptTreeItem.model_rebuild()


class DeptTreeRequest(BaseModel):
    with_count: bool = False


class DeptTreeResponse(BaseModel):
    code: int = 0
    message: str = "success"
    data: List[DeptTreeItem]
    trace_id: Optional[str] = None


class DeptCreateRequest(BaseModel):
    parent_id: Optional[str] = None
    name: str = Field(..., min_length=1, max_length=128)
    leader_id: Optional[str] = None
    sort_no: int = 0


class DeptCreateResponse(BaseModel):
    code: int = 0
    message: str = "success"
    data: dict
    trace_id: Optional[str] = None


class DeptUpdateRequest(BaseModel):
    name: Optional[str] = None
    leader_id: Optional[str] = None
    sort_no: Optional[int] = None
    parent_id: Optional[str] = None


class DeptUpdateResponse(BaseModel):
    code: int = 0
    message: str = "success"
    data: dict
    trace_id: Optional[str] = None


class DeptDeleteResponse(BaseModel):
    code: int = 0
    message: str = "success"
    data: None = None
    trace_id: Optional[str] = None