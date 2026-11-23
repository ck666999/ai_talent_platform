"""
导出服务 - 对应接口契约 1.14-1.17
POST /export/prepare, POST /talent/export, GET /exports/{id}, POST /logs/export
M1.4 五类出口之"导出"：二次确认 + 字段范围留痕 + 异步生成

2026-11-20 修正：
- 字段配置改用 PermContext 判定（原 getattr(role_code) 恒为 None，所有角色都落到 employee 配置）
- L3 字段（身份证/薪资/住址）对所有角色一律不导出（原 hr_lead/admin 配置违反 M1.3）
- 行数估算改为真实 COUNT（原硬编码 100）
"""
from sqlalchemy.orm import Session
from app.models.sys_export_task import SysExportTask
from app.core.config import settings
from app.exceptions import AppException
from app.core.permission_context import load_perm_context, PermContext
import hashlib
import json
from datetime import datetime, timedelta


class ExportService:
    def __init__(self, db: Session):
        self.db = db

    def _assert_export_allowed(self, export_type: str, ctx) -> None:
        """按导出类型校验权限点（prepare / submit 统一入口）。

        此前只校验登录态，普通员工可直接预检「操作日志导出」拿到全量行数与字段，
        绕过日志页的 log:read 限制。
        """
        required = {
            "talent": "talent:read",
            "log": "log:export",
            "report": "bi:report",
            "match_result": "match:compute",
        }.get(export_type)
        if required and not (ctx.is_admin or ctx.has_perm(required)):
            raise AppException(
                status_code=403,
                detail=f"无导出权限（需要 {required}）",
                code="40300",
            )

    # ---------- 1.14 前置校验 ----------
    def prepare_export(
        self,
        export_type: str,
        query_params: dict,
        current_user,
    ) -> dict:
        """导出前置校验：返回字段清单 + 行数估算 + confirmToken"""
        ctx = load_perm_context(self.db, current_user)
        self._assert_export_allowed(export_type, ctx)
        field_config = self._get_field_config(export_type, ctx)

        row_estimate = self._estimate_row_count(export_type, query_params, ctx)

        if row_estimate > 50000:
            raise AppException(
                status_code=400,
                detail="行数超限，请加筛选条件",
                code="40003",
            )

        confirm_token = hashlib.sha256(
            f"{export_type}{json.dumps(query_params, sort_keys=True)}{datetime.now().isoformat()}".encode()
        ).hexdigest()[:32]

        return {
            "fields": field_config["fields"],
            "excluded_fields": field_config["excluded_fields"],
            "row_estimate": row_estimate,
            "confirm_token": confirm_token,
            "expires_in": 300,  # 5 分钟
        }

    # ---------- 1.15 / 1.17 提交 ----------
    def submit_export(
        self,
        export_type: str,
        confirm_token: str,
        query_params: dict,
        current_user,
    ) -> dict:
        """提交导出任务（异步，由调度器每分钟扫描 pending 并生成文件）"""
        ctx = load_perm_context(self.db, current_user)
        self._assert_export_allowed(export_type, ctx)
        field_config = self._get_field_config(export_type, ctx)

        export_task = SysExportTask(
            tenant_id=1,
            export_type=export_type,
            query_params=query_params,
            field_scope=field_config["fields"],
            status="pending",
            confirm_token=confirm_token,
            # expire_at 列 NOT NULL：DB 默认值会被 ORM 的显式 NULL 覆盖，必须应用层赋值
            expire_at=datetime.now() + timedelta(days=7),
            created_by=int(current_user.id),
        )
        self.db.add(export_task)
        self.db.commit()
        self.db.refresh(export_task)

        return {
            "export_id": str(export_task.id),
            "status": export_task.status,
        }

    # ---------- 1.16 进度 ----------
    def get_export_status(
        self,
        export_id: str,
        user_id: int,
    ) -> dict:
        """查询导出进度，完成时返回下载链接"""
        export_task = (
            self.db.query(SysExportTask)
            .filter(
                SysExportTask.id == int(export_id),
                SysExportTask.created_by == user_id,
            )
            .first()
        )

        if not export_task:
            raise AppException(
                status_code=404,
                detail="导出任务不存在",
                code="40401",
            )

        return {
            "export_id": str(export_task.id),
            "status": export_task.status,
            "row_count": export_task.row_count,
            "file_size": None,
            "download_url": f"/api/v1/files/{export_task.file_id}" if export_task.file_id else None,
            "expire_at": export_task.expire_at.isoformat() if export_task.expire_at else None,
        }

    # ---------- 我的导出记录（导出中心页用） ----------
    def list_my_exports(
        self,
        user_id: int,
        page: int = 1,
        page_size: int = 20,
    ) -> dict:
        query = self.db.query(SysExportTask).filter(SysExportTask.created_by == user_id)
        total = query.count()
        tasks = (
            query.order_by(SysExportTask.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )
        return {
            "list": [
                {
                    "exportId": str(t.id),
                    "exportType": t.export_type,
                    "status": t.status,
                    "rowCount": t.row_count,
                    "lastError": t.last_error,
                    "createdAt": t.created_at.isoformat() if t.created_at else None,
                    "finishedAt": t.finished_at.isoformat() if t.finished_at else None,
                    "downloadUrl": f"/api/v1/files/{t.file_id}" if t.file_id else None,
                }
                for t in tasks
            ],
            "total": total,
            "page": page,
            "pageSize": page_size,
        }

    # ---------- 内部 ----------
    def _ctx(self, current_user) -> PermContext:
        return load_perm_context(self.db, current_user)

    def _get_field_config(
        self,
        export_type: str,
        ctx: PermContext,
    ) -> dict:
        """导出字段清单。

        规则（M1.3）：
        - L3 字段（身份证/薪资/详细住址）对所有角色一律不导出
        - 手机号属 L2：admin/hr_lead 明文；hr_specialist/biz_lead/employee 脱敏
        - 操作日志导出：固定审计字段，不含敏感载荷
        """
        if export_type == "log":
            fields = ["time", "user", "role", "action", "module", "target", "result", "ip"]
            return {"fields": fields, "excluded_fields": []}

        # 档案导出
        base = ["name", "city", "latest_company", "latest_position", "highest_edu", "major",
                "work_years", "expect_position"]
        if ctx.can_see_l2_plain():
            base = base + ["phone", "email"]
        else:
            base = base + ["phone_masked"]

        all_fields = base + ["id_card", "current_salary", "expect_salary", "address_detail"]
        return {
            "fields": base,
            "excluded_fields": [f for f in all_fields if f not in base],
        }

    def _estimate_row_count(
        self,
        export_type: str,
        query_params: dict,
        ctx: PermContext,
    ) -> int:
        """按查询条件真实 COUNT（并应用部门数据范围）"""
        from app.models.talent_profile import TalentProfile
        from app.models.sys_operation_log import SysOperationLog

        if export_type == "log":
            q = self.db.query(SysOperationLog)
            for k, col in (("module", SysOperationLog.module), ("action", SysOperationLog.action),
                           ("result", SysOperationLog.result)):
                v = query_params.get(k)
                if v:
                    q = q.filter(col == v)
            return q.count()

        # talent
        q = self.db.query(TalentProfile).filter(TalentProfile.deleted_at.is_(None))
        if not ctx.is_admin and ctx.scope_type != "all":
            if ctx.scope_type == "dept" and ctx.dept_id:
                q = q.filter(TalentProfile.dept_id == ctx.dept_id)
            else:
                q = q.filter(TalentProfile.id == -1)  # self 范围不可批量导出他人档案
        for k, col in (("subjectType", TalentProfile.subject_type), ("status", TalentProfile.status)):
            v = query_params.get(k)
            if v:
                q = q.filter(col == v)
        kw = query_params.get("keyword")
        if kw:
            like = f"%{kw}%"
            q = q.filter(
                TalentProfile.name.like(like)
                | TalentProfile.latest_company.like(like)
                | TalentProfile.latest_position.like(like)
            )
        return q.count()
