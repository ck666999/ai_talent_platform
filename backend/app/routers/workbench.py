"""
M8 智能工作台路由 - 接口契约 72-77

卡片级隔离的接口形态（M8.5）：
    GET /workbench/home              → 只返回布局 + 待办摘要 + 未读数（快）
    GET /workbench/home?card=xxx     → 单卡数据（前端并发请求，单卡 3 秒超时降级）
这样首页首屏不会被任一慢模块拖住；也不需要再造一个 /workbench/cards 路径破坏契约。
"""
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_db, require_perm
from app.core.permission_context import load_perm_context
from app.schemas.talent import ApiResponse
from app.schemas.workbench import NoticeSettingRequest, TodoHandleRequest
from app.services.notice_service import NoticeService
from app.services.search_service import SearchService
from app.services.todo_service import TodoService
from app.services.workbench_service import WorkbenchService

router = APIRouter(tags=["M8 智能工作台"])


# ============================================================
# 72 首页
# ============================================================
@router.get("/workbench/home", summary="首页布局 / 单卡片数据")
def workbench_home(
    card: Optional[str] = Query(None, description="传卡片 key 则只返回该卡数据"),
    noCache: bool = Query(False, description="跳过卡片缓存（调试/回归用，不写缓存）"),
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
):
    ctx = load_perm_context(db, user)
    svc = WorkbenchService(db)
    data = svc.card(ctx, card, use_cache=not noCache) if card else svc.home(ctx)
    return ApiResponse(code=0, data=data)


# ============================================================
# 73 待办列表
# ============================================================
@router.get("/todos", summary="统一待办池")
def list_todos(
    status: str = Query("open", pattern="^(open|done)$"),
    source: Optional[str] = None,
    groupBy: Optional[str] = Query(None, description="传 source 则按来源分组"),
    page: int = Query(1, ge=1),
    pageSize: int = Query(20, ge=1, le=100, alias="pageSize"),
    skipSync: bool = Query(False, description="调试用：跳过同步直接读表"),
    db: Session = Depends(get_db),
    user=Depends(require_perm("todo:read")),
):
    ctx = load_perm_context(db, user)
    data = TodoService(db).list(
        ctx, status=status, source=source, group_by=groupBy,
        page=page, page_size=pageSize, skip_sync=skipSync,
    )
    return ApiResponse(code=0, data=data)


# ============================================================
# 74 就地处理
# ============================================================
@router.post("/todos/{todo_id}/handle", summary="处理待办（就地操作）")
def handle_todo(
    todo_id: int,
    payload: TodoHandleRequest,
    db: Session = Depends(get_db),
    user=Depends(require_perm("todo:read")),
):
    ctx = load_perm_context(db, user)
    data = TodoService(db).handle(ctx, todo_id, payload.action, payload.payload)
    return ApiResponse(code=0, data=data)


# ============================================================
# 75 全局搜索
# ============================================================
@router.get("/search", summary="全局搜索（人/制度/岗位）")
def global_search(
    q: str = Query(..., min_length=1, max_length=64),
    types: Optional[str] = Query(None, description="person,doc,position 逗号分隔"),
    db: Session = Depends(get_db),
    user=Depends(require_perm("search:global")),
):
    ctx = load_perm_context(db, user)
    data = SearchService(db).search(ctx, q, types)
    return ApiResponse(code=0, data=data)


# ============================================================
# 76 通知
# ============================================================
@router.get("/notices", summary="通知列表")
def list_notices(
    type: Optional[str] = None,
    unreadOnly: bool = False,
    page: int = Query(1, ge=1),
    pageSize: int = Query(20, ge=1, le=100, alias="pageSize"),
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
):
    ctx = load_perm_context(db, user)
    data = NoticeService(db).list(
        ctx, type_=type, unread_only=unreadOnly, page=page, page_size=pageSize
    )
    return ApiResponse(code=0, data=data)


@router.post("/notices/read", summary="标记已读（不传 id 则全部已读）")
def mark_notices_read(
    noticeId: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
):
    ctx = load_perm_context(db, user)
    data = NoticeService(db).mark_read(ctx, int(noticeId) if noticeId else None)
    return ApiResponse(code=0, data=data)


# ============================================================
# 77 通知开关
# ============================================================
@router.get("/notices/settings", summary="通知开关（含 instant 不可关说明）")
def get_notice_settings(
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
):
    ctx = load_perm_context(db, user)
    return ApiResponse(code=0, data=NoticeService(db).get_settings(ctx))


@router.put("/notices/settings", summary="更新通知开关")
def update_notice_settings(
    payload: NoticeSettingRequest,
    db: Session = Depends(get_db),
    user=Depends(require_perm("notice:config")),
):
    ctx = load_perm_context(db, user)
    data = NoticeService(db).update_settings(ctx, payload)
    return ApiResponse(code=0, data=data)
