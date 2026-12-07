"""
M6 匹配 / 缺口 / 培训路由 - 对应接口契约 3.5-3.9
"""
from typing import Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.deps import get_db, require_perm
from app.core.permission_context import load_perm_context
from app.schemas.match import MatchComputeRequest, TrainingRecordCreate, TrainingRecordConfirm
from app.schemas.talent import ApiResponse
from app.services.gap_service import GapService
from app.services.match_service import MatchService
from app.services.training_service import TrainingService

router = APIRouter(tags=["M6 匹配与培训"])


# ============================================================
# 3.5 计算匹配
# ============================================================
@router.post("/match/compute", summary="计算岗位匹配")
def compute_match(
    payload: MatchComputeRequest,
    db: Session = Depends(get_db),
    user=Depends(require_perm("match:compute")),
):
    ctx = load_perm_context(db, user)
    data = MatchService(db).compute(
        ctx, int(payload.positionId), payload.profileIds, payload.limit
    )
    return ApiResponse(code=0, data=data)


# ============================================================
# 3.6 匹配列表（不返回分数，只给档位）
# ============================================================
@router.get("/match/{position_id}/list", summary="岗位匹配列表")
def list_matches(
    position_id: int,
    page: int = Query(1, ge=1),
    pageSize: int = Query(20, ge=1, le=100, alias="pageSize"),
    gradeBand: Optional[str] = None,
    sortBy: str = Query("score", description="score|shortfalls"),
    onlyApplicants: bool = Query(False, description="仅看期望岗位与当前岗位对应的候选人"),
    db: Session = Depends(get_db),
    user=Depends(require_perm("match:compute")),
):
    ctx = load_perm_context(db, user)
    data = MatchService(db).list_matches(
        ctx, position_id, page, pageSize, gradeBand, sortBy, onlyApplicants
    )
    return ApiResponse(code=0, data=data)


# ============================================================
# 3.7 匹配详情（可解释拆解）
# ============================================================
@router.get("/match/{match_id}/detail", summary="匹配详情与分数构成")
def match_detail(
    match_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_perm("match:compute")),
):
    ctx = load_perm_context(db, user)
    data = MatchService(db).get_detail(ctx, match_id)
    return ApiResponse(code=0, data=data)


# ============================================================
# 3.8 缺口三层视图
# ============================================================
@router.get("/gaps", summary="能力缺口（self/team/org）")
def get_gaps(
    view: str = Query(..., description="self|team|org"),
    profileId: Optional[str] = None,
    deptId: Optional[str] = None,
    positionId: Optional[str] = None,
    db: Session = Depends(get_db),
    user=Depends(require_perm("gap:read")),
):
    ctx = load_perm_context(db, user)
    data = GapService(db).query(ctx, view, profileId, deptId, positionId)
    return ApiResponse(code=0, data=data)


# ============================================================
# 3.9 培训履历
# ============================================================
@router.post("/training/records", status_code=status.HTTP_201_CREATED, summary="提交培训记录")
def create_training_record(
    payload: TrainingRecordCreate,
    db: Session = Depends(get_db),
    user=Depends(require_perm("training:self")),
):
    ctx = load_perm_context(db, user)
    rec = TrainingService(db).create(ctx, payload)
    return ApiResponse(code=0, data={"id": str(rec.id), "status": rec.status})


@router.get("/training/records", summary="培训记录列表")
def list_training_records(
    profileId: Optional[str] = None,
    page: int = Query(1, ge=1),
    pageSize: int = Query(20, ge=1, le=100, alias="pageSize"),
    db: Session = Depends(get_db),
    user=Depends(require_perm("training:read")),
):
    ctx = load_perm_context(db, user)
    data = TrainingService(db).list_records(
        ctx, int(profileId) if profileId else None, page, pageSize
    )
    return ApiResponse(code=0, data=data)


@router.post("/training/records/{record_id}/confirm", summary="确认/撤销培训记录")
def confirm_training_record(
    record_id: int,
    payload: TrainingRecordConfirm,
    db: Session = Depends(get_db),
    user=Depends(require_perm("training:confirm")),
):
    ctx = load_perm_context(db, user)
    data = TrainingService(db).confirm(ctx, record_id, payload.status)
    return ApiResponse(code=0, data=data)
