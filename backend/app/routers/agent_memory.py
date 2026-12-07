"""长期记忆接口：显式新增、查看、召回、纠错、删除。"""
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from app.core.config import settings
from app.core.deps import get_current_user, require_perm, get_db
from app.models.sys_user import SysUser
from app.db.session import SessionLocal
from app.services.memory_service import MemoryService

router = APIRouter(tags=["长期记忆"])


class MemoryCreate(BaseModel):
    content: str = Field(min_length=1, max_length=1000)
    memoryType: str = "semantic"
    sourceId: str | None = None


class MemoryCorrect(BaseModel):
    content: str = Field(min_length=1, max_length=1000)


def _enabled():
    if not settings.MEMORY_ENABLED or settings.MEMORY_WRITE_MODE != "explicit":
        raise HTTPException(status_code=403, detail="长期记忆未启用或未开放显式写入")


def _serialize(row):
    return {"id": row.id, "content": row.content, "memoryType": row.memory_type,
            "sourceType": row.source_type, "sourceId": row.source_id, "confidence": float(row.confidence),
            "version": row.version, "expiresAt": row.expires_at.isoformat() if row.expires_at else None}


@router.get("/agent/memories")
def list_memories(current_user: Annotated[SysUser, Depends(require_perm("memory:read"))],
                  db: Annotated[SessionLocal, Depends(get_db)]):
    _enabled()
    return {"code": 0, "message": "success", "data": [_serialize(r) for r in MemoryService(db).list(current_user.id)]}


@router.post("/agent/memories")
def create_memory(payload: MemoryCreate,
                  current_user: Annotated[SysUser, Depends(require_perm("memory:write"))],
                  db: Annotated[SessionLocal, Depends(get_db)]):
    _enabled()
    try:
        row = MemoryService(db).create(current_user.id, payload.content, payload.memoryType, payload.sourceId)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"code": 0, "message": "success", "data": _serialize(row)}


@router.get("/agent/memories/search")
def search_memories(current_user: Annotated[SysUser, Depends(require_perm("memory:read"))],
                    db: Annotated[SessionLocal, Depends(get_db)],
                    q: str = ""):
    _enabled()
    return {"code": 0, "message": "success", "data": [_serialize(r) for r in MemoryService(db).retrieve(current_user.id, q)]}


@router.put("/agent/memories/{memory_id}")
def correct_memory(memory_id: int, payload: MemoryCorrect,
                   current_user: Annotated[SysUser, Depends(require_perm("memory:write"))],
                   db: Annotated[SessionLocal, Depends(get_db)]):
    _enabled()
    try:
        return {"code": 0, "message": "success", "data": _serialize(MemoryService(db).correct(current_user.id, memory_id, payload.content))}
    except (ValueError, LookupError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/agent/memories/{memory_id}")
def delete_memory(memory_id: int,
                  current_user: Annotated[SysUser, Depends(require_perm("memory:write"))],
                  db: Annotated[SessionLocal, Depends(get_db)]):
    _enabled()
    if not MemoryService(db).delete(current_user.id, memory_id):
        raise HTTPException(status_code=404, detail="记忆不存在")
    return {"code": 0, "message": "success", "data": None}
