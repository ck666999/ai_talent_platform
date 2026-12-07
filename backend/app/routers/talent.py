"""
M2 人才档案与画像路由 - 对应接口契约 2.1-2.14

路由顺序要点：静态路径（/import、/search、/merge）必须注册在 /{profile_id} 之前，
否则 FastAPI 会把 "search" 当成 profile_id 解析并报 422。
"""
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Header, Query, UploadFile, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_db, require_perm
from app.core.permission_context import load_perm_context
from app.schemas.talent import (
    ApiResponse,
    TalentConfirmRequest,
    TalentQaRequest,
    TalentUpdateRequest,
)
from app.schemas.tag import DuplicateCheckRequest, MergeRequest, MergeUndoRequest
from app.schemas.h5 import InviteCreateRequest
from app.services.import_service import ImportService
from app.services.duplicate_service import DuplicateService
from app.services.h5_service import H5Service
from app.services.qa_service import QaService
from app.services.talent_service import TalentService
from app.services.tag_service import TagService
from app.utils.masking import build_detail, build_list_item

router = APIRouter(prefix="/talent", tags=["M2 人才档案"])


def _ctx(db: Session, user):
    return load_perm_context(db, user)


# ============================================================
# 2.1 批量导入（异步）
# ============================================================
@router.post("/import", status_code=status.HTTP_202_ACCEPTED, summary="批量导入简历")
def import_resumes(
    background: BackgroundTasks,
    batchName: str = Form(..., description="批次名，≤64 字符"),
    subjectType: str = Form(..., description="employee|candidate"),
    files: List[UploadFile] = File(...),
    db: Session = Depends(get_db),
    user=Depends(require_perm("talent:import")),
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
):
    from app.core.idempotency import run_idempotent

    ctx = _ctx(db, user)
    svc = ImportService(db)

    def _do():
        data = svc.create_batch(ctx, files, batchName, subjectType)
        tasks = data.pop("_tasks", [])
        if tasks:
            # 后台解析：不阻塞响应，前端用 batchId 轮询进度
            background.add_task(svc.process_batch, tasks)
        return data

    # 同一 Idempotency-Key 重复提交（连点/网络重试）不会产生第二个批次
    data = run_idempotent(db, idempotency_key, int(user.id), "talent.import", _do)
    return ApiResponse(code=0, message="success", data=data)


# ============================================================
# 2.2 批次进度
# ============================================================
@router.get("/import/{batch_id}", summary="查询导入批次进度")
def get_batch_status(
    batch_id: str,
    db: Session = Depends(get_db),
    user=Depends(require_perm("talent:import")),
):
    return ApiResponse(code=0, data=ImportService(db).get_batch_status(batch_id))


# ============================================================
# 2.3 重新解析
# ============================================================
@router.post("/parse/{task_id}/retry", summary="重试解析任务")
def retry_parse(
    task_id: int,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    user=Depends(require_perm("talent:import")),
):
    svc = ImportService(db)
    data = svc.retry_task(task_id)
    # 重试后重新跑一遍（同步小批量可接受；大批量应交给独立 worker）
    background.add_task(_rerun_single, db, task_id)
    return ApiResponse(code=0, data=data)


def _rerun_single(db: Session, task_id: int):
    from app.models.talent_parse_task import TalentParseTask
    task = db.query(TalentParseTask).get(task_id)
    if not task:
        return
    ImportService(db).process_batch([{
        "taskId": task.id,
        "batchName": None,
        "subjectType": "candidate",
        "deptId": None,
        "userId": None,
    }])


# ============================================================
# 2.8 检索（必须早于 /{profile_id}）
# ============================================================
@router.get("/search", summary="语义/字段检索")
def search_talents(
    q: str = Query(..., min_length=1),
    mode: str = "hybrid",
    city: Optional[str] = None,
    edu: Optional[str] = None,
    workYearsMin: Optional[float] = None,
    workYearsMax: Optional[float] = None,
    crossDept: bool = False,
    page: int = Query(1, ge=1),
    pageSize: int = Query(20, ge=1, le=100, alias="pageSize"),
    db: Session = Depends(get_db),
    user=Depends(require_perm("talent:read")),
):
    ctx = _ctx(db, user)
    data = TalentService(db).search(
        ctx, q, mode, city, edu, workYearsMin, workYearsMax, crossDept, page, pageSize
    )
    return ApiResponse(code=0, data=data)


# ============================================================
# 2.9 查重
# ============================================================
@router.post("/duplicate/check", summary="查重检测")
def duplicate_check(
    payload: DuplicateCheckRequest,
    db: Session = Depends(get_db),
    user=Depends(require_perm("talent:write")),
):
    data = DuplicateService(db).check(
        payload.profileId, payload.phone, payload.name, payload.latestCompany
    )
    return ApiResponse(code=0, data=data)


@router.post("/duplicate/not-duplicate", summary="标记为非重复（不再互相提示）")
def mark_not_duplicate(
    profileA: str = Query(...),
    profileB: str = Query(...),
    db: Session = Depends(get_db),
    user=Depends(require_perm("talent:write")),
):
    ctx = _ctx(db, user)
    data = DuplicateService(db).mark_not_duplicate(ctx, int(profileA), int(profileB))
    return ApiResponse(code=0, data=data)


# ============================================================
# 2.10 / 2.11 合并与撤销
# ============================================================
@router.post("/merge", summary="合并重复档案")
def merge_profiles(
    payload: MergeRequest,
    db: Session = Depends(get_db),
    user=Depends(require_perm("talent:merge")),
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
):
    from app.core.idempotency import run_idempotent

    ctx = _ctx(db, user)
    # 同一 Idempotency-Key 重复提交不会二次合并（否则第二次会报"已合并"错误）
    data = run_idempotent(
        db, idempotency_key, int(user.id), "talent.merge",
        lambda: DuplicateService(db).merge(
            ctx, int(payload.mainProfileId), int(payload.mergedProfileId),
            payload.fieldOverrides,
        ),
    )
    return ApiResponse(code=0, data=data)


@router.post("/merge/undo", summary="撤销合并（24 小时内）")
def undo_merge(
    payload: MergeUndoRequest,
    db: Session = Depends(get_db),
    user=Depends(require_perm("talent:merge")),
):
    ctx = _ctx(db, user)
    data = DuplicateService(db).undo(ctx, int(payload.mainProfileId))
    return ApiResponse(code=0, data=data)


# ============================================================
# 2.4 列表
# ============================================================
@router.get("", summary="档案列表")
def list_talents(
    page: int = Query(1, ge=1),
    pageSize: int = Query(20, ge=1, le=100, alias="pageSize"),
    subjectType: Optional[str] = None,
    status_: Optional[str] = Query(None, alias="status"),
    deptId: Optional[str] = None,
    keyword: Optional[str] = None,
    batchName: Optional[str] = None,
    edu: Optional[str] = None,
    db: Session = Depends(get_db),
    user=Depends(require_perm("talent:read")),
):
    ctx = _ctx(db, user)
    result = TalentService(db).list_talents(
        ctx, page, pageSize, subjectType, status_, deptId, keyword, batchName, edu
    )
    items = [build_list_item(p, ctx) for p in result["list"]]
    return ApiResponse(code=0, data={
        "list": items,
        "total": result["total"],
        "page": result["page"],
        "pageSize": result["pageSize"],
    })


# ============================================================
# 2.5 详情
# ============================================================
@router.get("/{profile_id}", summary="档案详情")
def get_talent(
    profile_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_perm("talent:read")),
):
    ctx = _ctx(db, user)
    svc = TalentService(db)
    p = svc.get_profile(ctx, profile_id)          # 无权限 → 404
    detail = build_detail(
        p, ctx,
        work_exps=svc.get_work_exps(profile_id),
        edus=svc.get_edus(profile_id),
        tags=TagService(db).get_profile_tags(profile_id),
    )
    return ApiResponse(code=0, data=detail)


# ============================================================
# 2.6 更新（乐观锁）
# ============================================================
@router.put("/{profile_id}", summary="编辑档案")
def update_talent(
    profile_id: int,
    payload: TalentUpdateRequest,
    db: Session = Depends(get_db),
    user=Depends(require_perm("talent:write")),
):
    ctx = _ctx(db, user)
    version = TalentService(db).update_profile(ctx, profile_id, payload)
    return ApiResponse(code=0, data={"version": version})


# ============================================================
# 2.7 确认低置信字段
# ============================================================
@router.post("/{profile_id}/confirm", summary="确认低置信字段")
def confirm_fields(
    profile_id: int,
    payload: TalentConfirmRequest,
    db: Session = Depends(get_db),
    user=Depends(require_perm("talent:write")),
):
    ctx = _ctx(db, user)
    data = TalentService(db).confirm_fields(ctx, profile_id, payload)
    return ApiResponse(code=0, data=data)


# ============================================================
# 2.16 候选人转员工（显式确认，单向 candidate -> employee）
#      只改档案类型，不自动建账号/分配角色
# ============================================================
@router.post("/{profile_id}/convert-to-employee", summary="候选人转员工")
def convert_to_employee(
    profile_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_perm("talent:write")),
):
    ctx = _ctx(db, user)
    data = TalentService(db).convert_to_employee(ctx, profile_id)
    return ApiResponse(code=0, data=data)


# ============================================================
# 2.12 变更历史
# ============================================================
@router.get("/{profile_id}/history", summary="字段变更历史")
def get_history(
    profile_id: int,
    page: int = Query(1, ge=1),
    pageSize: int = Query(20, ge=1, le=100, alias="pageSize"),
    field: Optional[str] = None,
    db: Session = Depends(get_db),
    user=Depends(require_perm("talent:read")),
):
    ctx = _ctx(db, user)
    data = TalentService(db).get_history(ctx, profile_id, page, pageSize, field)
    return ApiResponse(code=0, data=data)


# ============================================================
# 2.14 档案问答（拒答是业务结果：HTTP 200 + code 60002）
# ============================================================
@router.post("/{profile_id}/qa", summary="档案问答")
def talent_qa(
    profile_id: int,
    payload: TalentQaRequest,
    db: Session = Depends(get_db),
    user=Depends(require_perm("talent:read")),
):
    ctx = _ctx(db, user)
    svc = TalentService(db)
    p = svc.get_profile(ctx, profile_id)

    result = QaService(db).ask(p, payload.question)
    if result.get("refused"):
        # 业务性结果，不是系统错误：HTTP 200 + 60002，message 用拒答文案本身，
        # 避免跨档案/评价性拒答被误报成"档案内未找到"
        return ApiResponse(code=60002, message=result["answer"], data=result)
    return ApiResponse(code=0, data=result)


# ============================================================
# 2.15 候选人邀请链接（契约 1.13 的 HR 侧入口）
#      明文 token 只在响应里出现一次；重发即作废旧链接
# ============================================================
@router.post("/{profile_id}/invite", summary="创建/重发候选人 H5 邀请链接")
def create_invite(
    profile_id: int,
    payload: Optional[InviteCreateRequest] = None,
    db: Session = Depends(get_db),
    user=Depends(require_perm("talent:write")),
):
    ctx = _ctx(db, user)
    purpose = payload.purpose if payload else "fill_profile"
    data = H5Service(db).create_invite(ctx, profile_id, purpose)
    return ApiResponse(code=0, data=data)

