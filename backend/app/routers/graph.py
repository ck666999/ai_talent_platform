"""知识图谱查询与受控同步接口。"""
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.core.config import settings
from app.core.deps import get_current_user, require_perm, get_db
from app.core.permission_context import load_perm_context
from app.models.sys_user import SysUser
from app.db.session import SessionLocal
from app.services.graph_query_service import GraphQueryService
from app.services.graph_sync_service import GraphSyncService

router = APIRouter(tags=["知识图谱"])


@router.get("/graph/search")
def search(current_user: Annotated[SysUser, Depends(require_perm("graph:read"))],
           db: Annotated[SessionLocal, Depends(get_db)],
           q: str = "", type: str | None = None):
    if not settings.GRAPH_ENABLED:
        raise HTTPException(status_code=403, detail="知识图谱未启用")
    ctx = load_perm_context(db, current_user)
    return {"code": 0, "message": "success", "data": GraphQueryService(db).search(ctx, q, type)}


@router.post("/graph/sync")
def sync(current_user: Annotated[SysUser, Depends(require_perm("graph:sync"))],
         db: Annotated[SessionLocal, Depends(get_db)]):
    if not settings.GRAPH_ENABLED or not settings.GRAPH_SYNC_ENABLED:
        raise HTTPException(status_code=403, detail="图谱同步未启用")
    try:
        return {"code": 0, "message": "success", "data": GraphSyncService(db).sync()}
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"图谱同步失败，业务数据未改动：{exc}")
