"""
批量导入与解析编排 - 对应接口契约 2.1 / 2.2 / 2.3

异步模型：请求内只落库 + 建任务，解析在后台任务里跑（BackgroundTasks）。
生产建议换成独立 worker（扫 talent_parse_task 表），本期不引入 MQ（架构 ADR）。
"""
import time
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.permission_context import PermContext
from app.exceptions import AppException
from app.models.sys_file import SysFile
from app.models.talent_parse_task import TalentParseTask
from app.models.talent_profile import TalentProfile
from app.models.talent_work_exp import TalentWorkExp
from app.models.talent_edu import TalentEdu
from app.models.talent_duplicate_log import TalentDuplicateLog
from app.services import parser_service, storage_service
from app.services.tag_service import TagService
from app.services.talent_service import compute_completeness

ALLOWED_EXTS = {".pdf", ".docx", ".doc", ".jpg", ".jpeg", ".png", ".txt", ".md"}
MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_FILES = 500
# 建档低置信阈值：唯一基准值。todo_service.LOW_CONF 与前端 detail.vue 的
# CONF_THRESHOLD 必须与此一致，否则会出现「建档判 pending_confirm，
# 但详情页/待办都不给确认入口」的断点（方案 B 已统一为 0.8）。
LOW_CONFIDENCE_THRESHOLD = 0.8


class ImportService:
    def __init__(self, db: Session):
        self.db = db

    # ---------- 2.1 创建导入批次 ----------
    def create_batch(
        self,
        ctx: PermContext,
        files: list,
        batch_name: str,
        subject_type: str,
    ) -> dict:
        if subject_type not in ("employee", "candidate"):
            raise AppException(status_code=400, detail="subjectType 非法", code="40000")
        if not batch_name or len(batch_name) > 64:
            raise AppException(status_code=400, detail="batchName 必填且 ≤64 字符", code="40000")
        if len(files) > MAX_FILES:
            raise AppException(status_code=400, detail=f"单批最多 {MAX_FILES} 个文件", code="40000")

        batch_id = f"B{datetime.now():%Y%m%d}{int(time.time() * 1000) % 1000:03d}"
        accepted, rejected, task_ids = 0, 0, []
        rejected_list = []

        for f in files:
            filename = f.filename or "unnamed"
            ext = ("." + filename.rsplit(".", 1)[-1].lower()) if "." in filename else ""
            if ext not in ALLOWED_EXTS:
                rejected += 1
                rejected_list.append({
                    "fileName": filename,
                    "reason": "FILE_TYPE_NOT_ALLOWED",
                    "message": f"格式不支持：{ext or '无扩展名'}",
                })
                continue

            data = f.file.read()
            if len(data) > MAX_FILE_BYTES:
                rejected += 1
                rejected_list.append({
                    "fileName": filename,
                    "reason": "FILE_TOO_LARGE",
                    "message": "超过 20MB",
                })
                continue
            if not data:
                rejected += 1
                rejected_list.append({
                    "fileName": filename,
                    "reason": "EMPTY_FILE",
                    "message": "空文件",
                })
                continue

            sf = storage_service.save_upload(
                self.db, data, filename, biz_type="resume", uploaded_by=ctx.user_id
            )
            task = TalentParseTask(
                tenant_id=1,
                batch_id=batch_id,
                file_id=sf.id,
                source_type="scan" if ext in (".jpg", ".jpeg", ".png") else "text",
                status="pending",
            )
            self.db.add(task)
            self.db.flush()
            task_ids.append({
                "taskId": int(task.id),
                "fileId": int(sf.id),
                "fileName": filename,
                "batchName": batch_name,
                "subjectType": subject_type,
                "deptId": ctx.dept_id,
                "userId": ctx.user_id,
            })
            accepted += 1

        self.db.commit()

        return {
            "batchId": batch_id,
            "taskId": str(task_ids[0]["taskId"]) if task_ids else None,
            "accepted": accepted,
            "rejected": rejected,
            "rejectedList": rejected_list,
            "_tasks": task_ids,   # 内部用，router 组装响应时剥掉
        }

    # ---------- 后台执行 ----------
    def process_batch(self, tasks: list):
        """
        逐文件解析并落库。失败不中断整批（M2 D2.4：不允许静默丢弃）。
        """
        for item in tasks:
            try:
                self._process_one(item)
            except Exception as e:  # 单文件失败不影响其他文件
                self.db.rollback()
                task = self.db.query(TalentParseTask).get(item["taskId"])
                if task:
                    task.status = "failed"
                    task.reason_code = "file_corrupted"
                    task.error_msg = str(e)[:500]
                    self.db.commit()

    def _process_one(self, item: dict):
        task = self.db.query(TalentParseTask).get(item["taskId"])
        if not task or task.status not in ("pending", "failed"):
            return

        task.status = "parsing"
        self.db.commit()

        started = time.time()
        sf = self.db.query(SysFile).get(task.file_id)
        data = storage_service.read_object(sf.object_key) if sf else None
        if not data:
            task.status = "failed"
            task.reason_code = "file_corrupted"
            task.error_msg = "文件读取失败"
            self.db.commit()
            return

        result = parser_service.parse_file(data, sf.file_name)
        task.cost_ms = int((time.time() - started) * 1000)

        if not result.success:
            task.status = "failed"
            task.reason_code = result.reason_code or "fields_missing"
            task.error_msg = result.error_msg
            task.confidence = Decimal(str(result.confidence)) if result.confidence else None
            self.db.commit()
            return

        fields = result.fields

        # ---- 查重：手机/邮箱精确命中即判重（M2 D4.1 强通道）----
        dup = self._find_exact_duplicate(fields)
        if dup:
            self.db.add(TalentDuplicateLog(
                profile_a=dup.id, profile_b=dup.id,
                channel="phone" if fields.get("phone") else "email",
                similarity=Decimal("1.000"),
                decision="keep_both",     # 待人工在查重页处置
                decided_by=item.get("userId"),
            ))
            task.status = "failed"
            task.reason_code = "duplicate"
            task.error_msg = f"疑似重复档案（ID={dup.id}）"
            task.confidence = Decimal(str(result.confidence))
            self.db.commit()
            return

        # ---- 建档 ----
        profile = TalentProfile(
            tenant_id=1,
            subject_type=item["subjectType"],
            status="pending_confirm",
            name=fields.get("name"),
            phone=fields.get("phone"),
            email=fields.get("email"),
            city=fields.get("city"),
            birth_month=fields.get("birth_month"),
            highest_edu=fields.get("highest_edu"),
            has_work_exp=1 if fields.get("latest_company") or fields.get("work_years") else 0,
            work_years=Decimal(str(fields["work_years"])) if fields.get("work_years") else None,
            latest_company=fields.get("latest_company"),
            latest_position=fields.get("latest_position"),
            expect_salary_min=Decimal(str(fields["expect_salary_min"]))
            if fields.get("expect_salary_min") else None,
            source_batch=item.get("batchName"),
            parse_confidence=Decimal(str(result.confidence)),
            field_confidence=result.field_confidence,
            dept_id=item.get("deptId"),
            created_by=item.get("userId"),
            updated_by=item.get("userId"),
        )
        completeness, missing_l2 = compute_completeness(profile)
        profile.data_completeness = Decimal(str(completeness))
        # 无低置信字段（全部 ≥0.8）且 L2 齐全 → 直接 active
        low = [k for k, v in result.field_confidence.items() if v < LOW_CONFIDENCE_THRESHOLD]
        if not low and not missing_l2:
            profile.status = "active"
        elif missing_l2 and not low:
            profile.status = "incomplete"

        self.db.add(profile)
        self.db.flush()

        # ---- 结构化经历落子表：解析器只收齐整的行，这里按档案 ID 写入 ----
        for i, exp in enumerate(fields.get("work_experiences") or []):
            self.db.add(TalentWorkExp(
                profile_id=profile.id,
                company=exp["company"],
                position=exp.get("position"),
                start_month=exp.get("start_month"),
                end_month=exp.get("end_month"),
                sort_no=i,
            ))
        for edu in fields.get("educations") or []:
            self.db.add(TalentEdu(
                profile_id=profile.id,
                school=edu.get("school"),
                degree=edu.get("degree"),
                start_month=edu.get("start_month"),
                end_month=edu.get("end_month"),
            ))

        task.profile_id = profile.id
        task.status = "success"
        task.confidence = Decimal(str(result.confidence))

        TagService(self.db).recalc_rules(profile, item.get("userId"))
        self.db.commit()

    def _find_exact_duplicate(self, fields: dict) -> Optional[TalentProfile]:
        phone = fields.get("phone")
        email = fields.get("email")
        conds = []
        if phone:
            conds.append(TalentProfile.phone == phone)
        if email:
            conds.append(TalentProfile.email == email)
        if not conds:
            return None
        return (
            self.db.query(TalentProfile)
            .filter(
                TalentProfile.deleted_at.is_(None),
                TalentProfile.status != "merged",
                or_(*conds),
            )
            .first()
        )

    # ---------- 2.2 批次状态 ----------
    def get_batch_status(self, batch_id: str) -> dict:
        rows = (
            self.db.query(TalentParseTask)
            .filter(TalentParseTask.batch_id == batch_id)
            .all()
        )
        if not rows:
            raise AppException(status_code=404, detail="批次不存在", code="40401")

        total = len(rows)
        success = sum(1 for r in rows if r.status == "success")
        failed = sum(1 for r in rows if r.status == "failed")
        done = success + failed
        pending_confirm = sum(
            1 for r in rows
            if r.status == "success" and r.profile_id and self._profile_pending(r.profile_id)
        )

        if done < total:
            status = "pending" if done == 0 else "processing"
        else:
            status = "completed" if failed == 0 else "partial_failed"

        progress = round(done / total, 3) if total else 0.0
        avg_ms = sum(r.cost_ms or 0 for r in rows if r.cost_ms) / max(success, 1)
        eta = int(((total - done) * (avg_ms or 1500)) / 1000) if done < total else 0

        failed_list = []
        for r in rows:
            if r.status != "failed":
                continue
            sf = self.db.query(SysFile).get(r.file_id)
            failed_list.append({
                "fileName": sf.file_name if sf else "-",
                "reasonCode": r.reason_code or "fields_missing",
                "message": r.error_msg or "",
                "taskId": str(r.id),
            })

        batch_name = None
        first_profile = next((r.profile_id for r in rows if r.profile_id), None)
        if first_profile:
            p = self.db.query(TalentProfile).get(first_profile)
            batch_name = p.source_batch if p else None

        return {
            "batchId": batch_id,
            "batchName": batch_name,
            "status": status,
            "total": total,
            "success": success,
            "pendingConfirm": pending_confirm,
            "failed": failed,
            "progress": progress,
            "estimatedSecondsLeft": eta,
            "failedList": failed_list,
        }

    def _profile_pending(self, profile_id: int) -> bool:
        p = self.db.query(TalentProfile).get(profile_id)
        return bool(p and p.status == "pending_confirm")

    # ---------- 2.3 重试 ----------
    def retry_task(self, task_id: int) -> dict:
        task = self.db.query(TalentParseTask).get(task_id)
        if not task:
            raise AppException(status_code=404, detail="解析任务不存在", code="40401")
        if task.retry_count >= 3:
            raise AppException(
                status_code=409, detail="重试已超 3 次，建议转人工录入", code="40900"
            )
        task.retry_count += 1
        task.status = "pending"
        task.reason_code = None
        task.error_msg = None
        self.db.commit()
        return {"status": "pending", "retryCount": int(task.retry_count)}
