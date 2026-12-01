"""
角色 Schema - 对应接口契约 1.7-1.8
GET /roles, PUT /roles/{id}/perms
"""
from pydantic import BaseModel, Field
from typing import List, Optional


class RoleItem(BaseModel):
    id: str
    code: str
    name: str
    is_builtin: bool
    user_count: int
    data_scope: dict

    model_config = {"from_attributes": True}


class RoleListRequest(BaseModel):
    page: int = Field(1, ge=1)
    page_size: int = Field(20, ge=1, le=100)
    keyword: Optional[str] = None


class RoleListResponse(BaseModel):
    code: int = 0
    message: str = "success"
    data: dict
    trace_id: Optional[str] = None


class RolePermsRequest(BaseModel):
    perm_codes: List[str]
    data_scope: dict


class RolePermsResponse(BaseModel):
    code: int = 0
    message: str = "success"
    data: dict
    trace_id: Optional[str] = None