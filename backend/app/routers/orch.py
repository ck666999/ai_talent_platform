"""
M7 多智能体编排路由 - 接口契约 3.7（6 个接口）

权限：
    - 创建 / 续跑 / 取消：orch:run
    - 列表 / 详情：登录（非管理层只看自己创建的）
    - 确认下发：orch:confirm
"""
from typing import Optional

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_db, require_perm
from app.core.permission_context import load_perm_context
from app.schemas.talent import ApiResponse
from app.services.orch_service import OrchService

router = APIRouter(tags=["M7 多智能体编排"])


class OrchTaskCreateRequest(BaseModel):
    type: str = Field(..., description="onboarding_package|recommend_package|quarterly_review")
    targetId: str = Field(..., description="T1=员工档案ID；T2=岗位ID；T3=部门ID（0 表示全公司）")
    params: Optional[dict] = Field(None, description="T1 需 positionId")


# ============================================================
# 66 创建编排任务
# ============================================================
@router.post("/orchestrate/tasks", status_code=status.HTTP_201_CREATED, summary="创建编排任务")
def create_task(
    payload: OrchTaskCreateRequest,
    db: Session = Depends(get_db),
    user=Depends(require_perm("orch:run")),
):
    ctx = load_perm_context(db, user)
    data = OrchService(db).create_task(
        ctx, payload.type, int(payload.targetId), payload.params
    )
    return ApiResponse(code=0, data=data)


# ============================================================
# 67 任务列表
# ============================================================
@router.get("/orchestrate/tasks", summary="编排任务列表")
def list_tasks(
    page: int = Query(1, ge=1),
    pageSize: int = Query(20, ge=1, le=100, alias="pageSize"),
    type: Optional[str] = None,
    status: Optional[str] = None,
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
):
    ctx = load_perm_context(db, user)
    data = OrchService(db).list_tasks(ctx, page, pageSize, type, status)
    return ApiResponse(code=0, data=data)


# ============================================================
# 68 任务详情（含节点轨迹）
# ============================================================
@router.get("/orchestrate/tasks/{task_id}", summary="编排任务详情")
def get_task(
    task_id: int,
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
):
    ctx = load_perm_context(db, user)
    data = OrchService(db).get_task(ctx, task_id)
    return ApiResponse(code=0, data=data)


# ============================================================
# 69 确认下发
# ============================================================
@router.post("/orchestrate/tasks/{task_id}/confirm", summary="确认下发")
def confirm_task(
    task_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_perm("orch:confirm")),
):
    ctx = load_perm_context(db, user)
    data = OrchService(db).confirm_task(ctx, task_id)
    return ApiResponse(code=0, data=data)


# ============================================================
# 70 从失败节点续跑
# ============================================================
@router.post("/orchestrate/tasks/{task_id}/resume", summary="从失败节点续跑")
def resume_task(
    task_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_perm("orch:run")),
):
    ctx = load_perm_context(db, user)
    data = OrchService(db).resume_task(ctx, task_id)
    return ApiResponse(code=0, data=data)


# ============================================================
# 71 取消
# ============================================================
@router.post("/orchestrate/tasks/{task_id}/cancel", summary="取消任务")
def cancel_task(
    task_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_perm("orch:run")),
):
    ctx = load_perm_context(db, user)
    data = OrchService(db).cancel_task(ctx, task_id)
    return ApiResponse(code=0, data=data)
