"""
M3 知识库路由 - 接口契约 3.3（7 个接口）

权限：
    - 上传/档位/下架/版本：HR 负责人 + 系统管理员
    - 列表：按三档权限（public/internal/restricted）
    - 问答：所有登录用户
    - 未命中清单：HR 负责人 + 系统管理员
"""
from typing import Optional

from fastapi import APIRouter, Depends, File, UploadFile, Query, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_db, require_perm
from app.core.permission_context import load_perm_context
from app.schemas.kb import FillMissRequest
from app.schemas.talent import ApiResponse
from app.services.kb_service import KbService

router = APIRouter(tags=["M3 知识库"])


# ============================================================
# 30 上传文档
# ============================================================
@router.post("/kb/docs", status_code=status.HTTP_201_CREATED, summary="上传知识库文档")
def upload_doc(
    file: UploadFile = File(...),
    category: str = Query("hr_policy", description="hr_policy|process|regulation|manual"),
    access_level: str = Query("internal", description="public|internal|restricted"),
    db: Session = Depends(get_db),
    user=Depends(require_perm("kb:write")),
):
    ctx = load_perm_context(db, user)
    data = file.file.read()
    result = KbService(db).upload_doc(ctx, file.filename, data, category, access_level)
    return ApiResponse(code=0, data=result)


# ============================================================
# 31 文档列表
# ============================================================
@router.get("/kb/docs", summary="知识库文档列表")
def list_docs(
    page: int = Query(1, ge=1),
    pageSize: int = Query(20, ge=1, le=100, alias="pageSize"),
    category: Optional[str] = None,
    keyword: Optional[str] = None,
    db: Session = Depends(get_db),
    user=Depends(require_perm("kb:read")),
):
    ctx = load_perm_context(db, user)
    data = KbService(db).list_docs(ctx, page, pageSize, category, keyword)
    return ApiResponse(code=0, data=data)


# ============================================================
# 32 调整档位
# ============================================================
@router.put("/kb/docs/{doc_id}/level", summary="调整文档档位")
def set_doc_level(
    doc_id: int,
    access_level: str = Query(..., description="public|internal|restricted"),
    db: Session = Depends(get_db),
    user=Depends(require_perm("kb:write")),
):
    ctx = load_perm_context(db, user)
    result = KbService(db).set_level(ctx, doc_id, access_level)
    return ApiResponse(code=0, data=result)


# ============================================================
# 33 下架文档
# ============================================================
@router.delete("/kb/docs/{doc_id}", summary="下架知识库文档")
def archive_doc(
    doc_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_perm("kb:write")),
):
    ctx = load_perm_context(db, user)
    result = KbService(db).archive_doc(ctx, doc_id)
    return ApiResponse(code=0, data=result)


# ============================================================
# 34 版本历史
# ============================================================
@router.get("/kb/docs/{doc_id}/versions", summary="文档版本历史")
def list_versions(
    doc_id: int,
    db: Session = Depends(get_db),
    user=Depends(require_perm("kb:read")),
):
    ctx = load_perm_context(db, user)
    data = KbService(db).list_versions(ctx, doc_id)
    return ApiResponse(code=0, data=data)


# ============================================================
# 35 知识问答
# ============================================================
@router.post("/kb/ask", summary="知识库问答")
def kb_ask(
    question: str = Query(..., min_length=1, max_length=512),
    db: Session = Depends(get_db),
    user=Depends(require_perm("kb:ask")),
):
    ctx = load_perm_context(db, user)
    data = KbService(db).ask(ctx, question)
    return ApiResponse(code=0, data=data)


# ============================================================
# 36 未命中清单
# ============================================================
@router.get("/kb/miss-questions", summary="未命中问题清单")
def list_miss_questions(
    db: Session = Depends(get_db),
    user=Depends(require_perm("kb:read")),
):
    ctx = load_perm_context(db, user)
    data = KbService(db).list_miss_questions(ctx)
    return ApiResponse(code=0, data=data)


# ============================================================
# 36b 补充入库（页面按钮触发）
# ============================================================
@router.post("/kb/miss-questions/{miss_id}/fill", summary="补充未命中问题入库")
def fill_miss_question(
    miss_id: int,
    payload: FillMissRequest,
    db: Session = Depends(get_db),
    user=Depends(require_perm("kb:write")),
):
    ctx = load_perm_context(db, user)
    data = KbService(db).fill_miss(
        ctx, miss_id,
        content=payload.content,
        category=payload.category,
        access_level=payload.accessLevel,
        title=payload.title,
    )
    return ApiResponse(code=0, data=data)
