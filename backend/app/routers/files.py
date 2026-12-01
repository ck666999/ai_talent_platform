"""
文件下载路由 - 导出产物 / 上传文件下载
GET /files/{file_id}

权限：管理员或文件属主（uploaded_by 匹配，或文件关联的导出任务 created_by 匹配）。
文件流式返回；找不到或无权返回 404（不暴露存在性）。
"""
from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.sys_file import SysFile
from app.models.sys_export_task import SysExportTask
from app.core.deps import get_current_user
from app.core.permission_context import load_perm_context

router = APIRouter(prefix="/files", tags=["文件"])


@router.get("/{file_id}", summary="下载文件")
def download_file(
    file_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    rec = db.query(SysFile).filter(SysFile.id == file_id, SysFile.deleted_at.is_(None)).first()
    if not rec:
        return Response(status_code=404)

    uid = int(current_user.id)
    # 属主：直接上传人
    if rec.uploaded_by == uid:
        pass
    else:
        ctx = load_perm_context(db, current_user)
        if ctx.is_admin:
            pass
        else:
            # 导出产物：导出任务创建人可下载
            task = (
                db.query(SysExportTask)
                .filter(SysExportTask.file_id == file_id, SysExportTask.created_by == uid)
                .first()
            )
            if not task:
                return Response(status_code=404)

    from app.services.storage_service import read_object

    data = read_object(rec.object_key)
    if data is None:
        return Response(status_code=404)

    return Response(
        content=data,
        media_type=rec.content_type or "application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{rec.file_name}",
        },
    )
