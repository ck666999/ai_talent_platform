"""
部门路由 - 对应接口契约 1.9-1.12
GET /depts/tree, POST /depts, PUT /depts/{id}, DELETE /depts/{id}
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.services.dept_service import DeptService
from app.schemas.dept import (
    DeptTreeRequest,
    DeptTreeResponse,
    DeptCreateRequest,
    DeptCreateResponse,
    DeptUpdateRequest,
    DeptUpdateResponse,
    DeptDeleteResponse,
)
from app.core.deps import get_current_user, require_perm

router = APIRouter(prefix="/depts", tags=["组织架构"])


@router.get("/tree", response_model=DeptTreeResponse, summary="部门树")
def list_dept_tree(
    with_count: bool = False,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    """获取部门树，所有登录用户可读，用于筛选器"""
    service = DeptService(db)
    tree = service.list_dept_tree(with_count=with_count)
    return DeptTreeResponse(
        code=0,
        message="success",
        data=tree,
        trace_id=None,
    )


@router.post("", response_model=DeptCreateResponse, status_code=status.HTTP_201_CREATED, summary="新建部门")
def create_dept(
    dept_in: DeptCreateRequest,
    db: Session = Depends(get_db),
    current_user=Depends(require_perm("dept:write")),
):
    """新建部门"""
    service = DeptService(db)
    try:
        dept = service.create_dept(dept_in)
    except Exception as e:
        if hasattr(e, "status_code") and e.status_code == 409:
            raise e
        raise HTTPException(status_code=500, detail="新建部门失败")

    return DeptCreateResponse(
        code=0,
        message="success",
        data={"id": str(dept.id), "path": dept.path},
        trace_id=None,
    )


@router.put("/{dept_id}", response_model=DeptUpdateResponse, summary="编辑部门")
def update_dept(
    dept_id: int,
    dept_in: DeptUpdateRequest,
    db: Session = Depends(get_db),
    current_user=Depends(require_perm("dept:write")),
):
    """编辑部门"""
    service = DeptService(db)
    try:
        dept = service.update_dept(dept_id, dept_in)
    except Exception as e:
        if hasattr(e, "status_code") and e.status_code == 404:
            raise e
        if hasattr(e, "status_code") and e.status_code == 409:
            raise e
        raise HTTPException(status_code=500, detail="编辑部门失败")

    return DeptUpdateResponse(
        code=0,
        message="success",
        data={"moved_children": 0},
        trace_id=None,
    )


@router.delete("/{dept_id}", response_model=DeptDeleteResponse, summary="删除部门")
def delete_dept(
    dept_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(require_perm("dept:write")),
):
    """删除部门，有人员或子部门时返回 40900"""
    service = DeptService(db)
    try:
        service.delete_dept(dept_id)
    except Exception as e:
        if hasattr(e, "status_code") and e.status_code == 409:
            raise e
        if hasattr(e, "status_code") and e.status_code == 404:
            raise e
        raise HTTPException(status_code=500, detail="删除部门失败")

    return DeptDeleteResponse(code=0, message="success", data=None, trace_id=None)