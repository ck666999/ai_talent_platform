"""
操作日志服务 - 对应接口契约 1.12
GET /logs
M1.5 全量操作日志
"""
from sqlalchemy.orm import Session
from app.models.sys_operation_log import SysOperationLog
from app.models.sys_user import SysUser
from sqlalchemy import func, desc
from typing import Optional


class LogService:
    def __init__(self, db: Session):
        self.db = db

    def list_logs(
        self,
        page: int,
        page_size: int,
        start_at: Optional[str] = None,
        end_at: Optional[str] = None,
        user_id: Optional[str] = None,
        action: Optional[str] = None,
        module: Optional[str] = None,
        result: Optional[str] = None,
    ) -> dict:
        """操作日志查询"""
        query = self.db.query(SysOperationLog)

        if start_at:
            query = query.filter(SysOperationLog.created_at >= start_at)
        if end_at:
            query = query.filter(SysOperationLog.created_at <= end_at)
        if user_id:
            query = query.filter(SysOperationLog.user_id == int(user_id))
        if action:
            query = query.filter(SysOperationLog.action == action)
        if module:
            query = query.filter(SysOperationLog.module == module)
        if result:
            query = query.filter(SysOperationLog.result == result)

        total = query.count()
        logs = (
            query.order_by(desc(SysOperationLog.created_at))
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )

        # 获取用户名称
        user_ids = [l.user_id for l in logs if l.user_id]
        user_map = {}
        if user_ids:
            users = (
                self.db.query(SysUser.id, SysUser.real_name)
                .filter(SysUser.id.in_(user_ids))
                .all()
            )
            user_map = {u[0]: u[1] for u in users}

        items = []
        for l in logs:
            created_at = l.created_at.isoformat() if l.created_at else None
            user_id = str(l.user_id) if l.user_id else None
            target_id = str(l.target_id) if l.target_id else None
            # 契约 1.12 要求 camelCase；同时保留 snake_case 别名兼容旧脚本与内部消费方
            items.append(
                {
                    "id": str(l.id),
                    "createdAt": created_at,
                    "created_at": created_at,
                    "userId": user_id,
                    "user_id": user_id,
                    "userName": user_map.get(l.user_id),
                    "user_name": user_map.get(l.user_id),
                    "userRole": l.user_role,
                    "user_role": l.user_role,
                    "action": l.action,
                    "module": l.module,
                    "targetType": l.target_type,
                    "target_type": l.target_type,
                    "targetId": target_id,
                    "target_id": target_id,
                    "result": l.result,
                    "ip": l.ip,
                    "ua": l.ua,
                    "traceId": l.trace_id,
                    "trace_id": l.trace_id,
                }
            )

        return {
            "list": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "pageSize": page_size,
        }