"""
候选人临时链接服务 - 对应接口契约 1.13
POST /h5/token
候选人用 HR 发送的临时链接换取访问 token

【安全要点】
- 库里只存 token 的 SHA256 哈希，明文只在 HR 发出的链接里出现一次
- used_at 非空 / revoked_at 非空 / 已过期 → 一律 401，不区分原因细节（防探测）
- 手机号必须与邀请一致；验证码为动态 6 位码，哈希落库，明文只走短信
"""
import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy.orm import Session

from app.models.candidate_invite import CandidateInvite
from app.services.sms_service import SmsService
from app.models.talent_profile import TalentProfile
from app.core.security import create_candidate_token
from app.core.config import settings
from app.core.permission_context import apply_scope
from app.exceptions import AppException

INVITE_DAYS = 7
VALID_PURPOSES = ("fill_profile", "upload_resume")


class H5Service:
    def __init__(self, db: Session):
        self.db = db

    def _valid_invite(self, invite_token: str, phone: Optional[str] = None) -> CandidateInvite:
        """按明文 token 找有效邀请；可选校验手机号。发码与兑换共用同一入口。"""
        token_hash = hashlib.sha256(invite_token.encode()).hexdigest()
        invite = (
            self.db.query(CandidateInvite)
            .filter(CandidateInvite.token_hash == token_hash)
            .first()
        )
        if not invite or invite.revoked_at is not None:
            raise AppException(status_code=401, detail="链接失效，请联系 HR 重新发送", code="40104")
        if invite.used_at is not None:
            raise AppException(status_code=401, detail="链接已被使用，请联系 HR 重新发送", code="40104")
        if invite.expires_at <= datetime.now():
            raise AppException(status_code=401, detail="链接已过期（7 天有效），请联系 HR 重新发送", code="40104")
        if phone is not None and invite.phone != phone:
            raise AppException(status_code=401, detail="手机号与邀请不一致", code="40102")
        return invite

    def send_sms_code(self, invite_token: str, phone: str) -> dict:
        """H5 点「获取验证码」：先确认邀请有效，再发码落库。"""
        invite = self._valid_invite(invite_token, phone)
        return SmsService(self.db).send_code(invite, phone)

    def exchange_token(
        self,
        invite_token: str,
        phone: str,
        sms_code: str,
    ) -> dict:
        """候选人链接换 token（动态验证码，一次性链接）"""
        # 先校验邀请与手机号，避免用错误手机号探测验证码状态
        invite = self._valid_invite(invite_token, phone)
        SmsService(self.db).verify_code(invite, phone, sms_code)

        # ---- 标记为已使用（一次性：此后任何换取都会被拒）----
        invite.used_at = datetime.now()
        invite.access_count += 1  # 兑换次数，正常恒为 1（一次性语义的留痕）
        self.db.commit()

        # ---- 姓名（档案可能已合并/删除，查不到就留空，不阻断换 token）----
        profile = self.db.get(TalentProfile, invite.profile_id)
        name = profile.name if profile else ""

        # ---- 生成 accessToken（2 小时，scope=candidate，sub=profile_id）----
        # purpose 由服务端按邀请记录签发，客户端无法伪造；补录接口据此隔离用途
        access_token = create_candidate_token(
            subject=str(invite.profile_id), purpose=invite.purpose
        )

        return {
            "access_token": access_token,
            "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
            "profile_id": str(invite.profile_id),
            "name": name or "",
            "phone_masked": f"{invite.phone[:3]}****{invite.phone[-4:]}" if invite.phone else "",
        }

    # ==========================================================
    # 候选人侧：自助补录档案字段（purpose=fill_profile）
    # ==========================================================
    # 候选人可改字段白名单：排除 phone（邀请凭证）、薪资与住址明细。
    # 与 PC 端共用 CAMEL_MAP / GROUP_FIELD_MAP / 数值日期转换，口径一致。
    FILL_BASIC = {
        "email", "city", "gender", "birth_month",
        "highest_edu", "major", "grad_month",
    }
    FILL_WORK = {"latest_company", "latest_position", "work_years", "industry"}
    FILL_EXPECT = {"expect_position", "expect_city", "available_date"}

    def fill_profile(self, profile: TalentProfile, payload) -> dict:
        """候选人自助补录：只改白名单字段，重算完整度与 L2 状态，写变更日志。"""
        from datetime import date
        from decimal import Decimal
        from app.services.talent_service import (
            CAMEL_MAP, GROUP_FIELD_MAP, NUMERIC_FIELDS, DATE_FIELDS,
            compute_completeness, _to_decimal, _to_date,
        )
        from app.services.tag_service import TagService
        from app.models.talent_change_log import TalentChangeLog

        # 关键：依赖注入的 profile 可能绑定在另一个 Session 上，必须用当前 Session
        # 重新加载，否则 setattr 的修改不会被本 Session 的 commit 持久化。
        profile = self.db.get(TalentProfile, profile.id)

        groups = (
            ("basic", payload.basic, self.FILL_BASIC),
            ("work", payload.work, self.FILL_WORK),
            ("expectation", payload.expectation, self.FILL_EXPECT),
        )
        patches: dict = {}
        for group_name, group, allowed in groups:
            if group is None:
                continue
            for k, v in group.model_dump(exclude_unset=True).items():
                attr = GROUP_FIELD_MAP.get(group_name, {}).get(k) or CAMEL_MAP.get(k)
                if attr in allowed:
                    patches[attr] = v

        if not patches:
            return {
                "version": profile.version,
                "completeness": float(profile.data_completeness or 0),
                "status": profile.status,
                "updatedFields": [],
            }

        updated = []
        for attr, raw in patches.items():
            old = getattr(profile, attr)
            if attr in NUMERIC_FIELDS:
                new = _to_decimal(raw)
            elif attr in DATE_FIELDS:
                new = _to_date(raw)
            else:
                new = raw.strip() if isinstance(raw, str) else raw
            if str(old) == str(new):
                continue
            setattr(profile, attr, new)
            self.db.add(TalentChangeLog(
                profile_id=profile.id, field_name=attr,
                old_value=None if old is None else str(old),
                new_value=None if new is None else str(new),
                source="candidate_self", changed_by=None,
            ))
            updated.append(attr)

        if not updated:
            return {
                "version": profile.version,
                "completeness": float(profile.data_completeness or 0),
                "status": profile.status,
                "updatedFields": [],
            }

        # 完整度 + L2 状态重算（与 PC 端 2.6 编辑口径一致）
        completeness, missing_l2 = compute_completeness(profile)
        profile.data_completeness = Decimal(str(completeness))
        if profile.status in ("active", "incomplete"):
            profile.status = "incomplete" if missing_l2 else "active"
        profile.version = (profile.version or 0) + 1
        profile.updated_at = datetime.now()

        self.db.flush()
        TagService(self.db).recalc_rules(profile, None)
        self.db.commit()

        return {
            "version": profile.version,
            "completeness": completeness,
            "status": profile.status,
            "missingL2": missing_l2,
            "updatedFields": updated,
        }

    # ==========================================================
    # HR 侧：创建 / 重发候选人邀请链接
    # ==========================================================
    def create_invite(self, ctx, profile_id: int, purpose: str = "fill_profile") -> dict:
        """为候选人生成 H5 邀请链接。

        规则（契约 1.13）：
        - 只能邀请候选人（subject_type=candidate），员工不发临时链接
        - 明文 token 只在响应里出现一次，库中存 SHA256
        - 重发 = 旧链接立即作废（revoked_at 置位），再签一条新的
        - 行级权限：看不到该档案的 HR 拿到 404（不暴露档案存在性）
        """
        if purpose not in VALID_PURPOSES:
            raise AppException(
                status_code=400,
                detail=f"purpose 仅支持 {'/'.join(VALID_PURPOSES)}",
                code="40000",
            )

        q = self.db.query(TalentProfile).filter(
            TalentProfile.id == profile_id,
            TalentProfile.deleted_at.is_(None),
        )
        q = apply_scope(q, TalentProfile, ctx)
        profile = q.first()
        if not profile:
            raise AppException(status_code=404, detail="档案不存在", code="40401")
        if profile.subject_type != "candidate":
            raise AppException(
                status_code=400,
                detail="仅候选人可发临时链接（在职员工不发）",
                code="40000",
            )
        if not profile.phone:
            raise AppException(
                status_code=400,
                detail="档案缺手机号，无法绑定邀请（请先补录）",
                code="40000",
            )

        # 重发：作废该档案所有仍有效的旧链接（未用/未撤/未过期的全部失效）
        now = datetime.now()
        self.db.query(CandidateInvite).filter(
            CandidateInvite.profile_id == profile_id,
            CandidateInvite.used_at.is_(None),
            CandidateInvite.revoked_at.is_(None),
        ).update({"revoked_at": now}, synchronize_session=False)

        raw_token = secrets.token_urlsafe(24)
        invite = CandidateInvite(
            tenant_id=1,
            token_hash=hashlib.sha256(raw_token.encode()).hexdigest(),
            profile_id=profile_id,
            phone=profile.phone,
            purpose=purpose,
            expires_at=now + timedelta(days=INVITE_DAYS),
            created_by=ctx.user_id,
        )
        self.db.add(invite)
        self.db.commit()

        return {
            "inviteId": str(invite.id),
            # 明文 token 只在这里出现一次，后续任何接口都查不到
            "inviteToken": raw_token,
            "inviteUrl": f"{settings.FRONTEND_BASE_URL}/h5?inviteToken={raw_token}",
            "profileId": str(profile_id),
            "name": profile.name or "",
            "phone": profile.phone,
            "purpose": purpose,
            "expiresAt": invite.expires_at.isoformat(),
            "validDays": INVITE_DAYS,
        }

    # ==========================================================
    # 候选人侧：自助上传简历（R-007 自助入口，同一解析管线）
    # ==========================================================
    ALLOWED_EXTS = {".pdf", ".docx", ".doc", ".jpg", ".jpeg", ".png", ".txt", ".md"}
    MAX_FILE_BYTES = 20 * 1024 * 1024
    MAX_SELF_FILES = 3

    def self_upload(self, profile: TalentProfile, files: list, background) -> dict:
        """候选人自助上传简历。

        与 HR 批量导入共用 parser_service 管线，差别在于：
        - 解析结果不新建档案，只回填候选人自己的档案（空字段才填，不覆盖已有值）
        - 判重通道跳过本人（自己传自己的简历不是重复档案）
        """
        from app.services import storage_service
        from app.models.talent_parse_task import TalentParseTask
        from app.models.talent_file import TalentFile
        from app.models.sys_file import SysFile
        import time as _time

        if not files:
            raise AppException(status_code=400, detail="请选择要上传的文件", code="40000")
        if len(files) > self.MAX_SELF_FILES:
            raise AppException(
                status_code=400,
                detail=f"单次最多上传 {self.MAX_SELF_FILES} 个文件",
                code="40000",
            )

        batch_id = f"SELF{datetime.now():%Y%m%d}{int(_time.time() * 1000) % 1000:03d}"
        accepted, task_ids, rejected = 0, [], []

        for f in files:
            filename = f.filename or "unnamed"
            ext = ("." + filename.rsplit(".", 1)[-1].lower()) if "." in filename else ""
            if ext not in self.ALLOWED_EXTS:
                rejected.append({"fileName": filename, "reason": "FILE_TYPE_NOT_ALLOWED",
                                 "message": f"格式不支持：{ext or '无扩展名'}"})
                continue
            data = f.file.read()
            if not data:
                rejected.append({"fileName": filename, "reason": "EMPTY_FILE", "message": "空文件"})
                continue
            if len(data) > self.MAX_FILE_BYTES:
                rejected.append({"fileName": filename, "reason": "FILE_TOO_LARGE", "message": "超过 20MB"})
                continue

            sf = storage_service.save_upload(
                self.db, data, filename, biz_type="resume", uploaded_by=None
            )
            task = TalentParseTask(
                tenant_id=1,
                batch_id=batch_id,
                file_id=sf.id,
                profile_id=profile.id,
                source_type="scan" if ext in (".jpg", ".jpeg", ".png") else "text",
                status="pending",
            )
            self.db.add(task)
            self.db.flush()
            self.db.add(TalentFile(
                profile_id=profile.id,
                file_id=sf.id,
                file_type=ext.lstrip(".")[:16],
                source="self",
            ))
            task_ids.append({"taskId": int(task.id), "fileName": filename})
            accepted += 1

        self.db.commit()

        # 后台跑统一解析管线（与 HR 批量导入同一 parser_service）
        for t in task_ids:
            background.add_task(self._run_self_parse, t["taskId"], profile.id)

        return {
            "batchId": batch_id,
            "accepted": accepted,
            "rejected": len(rejected),
            "rejectedList": rejected,
            "tasks": [{"taskId": str(t["taskId"]), "fileName": t["fileName"]} for t in task_ids],
        }

    def _run_self_parse(self, task_id: int, profile_id: int) -> None:
        """后台执行：解析 → 回填本人档案。失败不中断（与批量导入同一容错策略）。"""
        from app.services.import_service import LOW_CONFIDENCE_THRESHOLD
        from app.services import parser_service
        from app.models.talent_parse_task import TalentParseTask
        from app.models.sys_file import SysFile
        from app.services import storage_service
        from decimal import Decimal
        import time as _time

        task = self.db.query(TalentParseTask).get(task_id)
        if not task or task.status != "pending":
            return
        task.status = "parsing"
        self.db.commit()

        started = _time.time()
        sf = self.db.query(SysFile).get(task.file_id)
        data = storage_service.read_object(sf.object_key) if sf else None
        if not data:
            task.status = "failed"
            task.reason_code = "file_corrupted"
            task.error_msg = "文件读取失败"
            self.db.commit()
            return

        result = parser_service.parse_file(data, sf.file_name)
        task.cost_ms = int((_time.time() - started) * 1000)
        task.confidence = Decimal(str(result.confidence)) if result.confidence else None

        if not result.success:
            task.status = "failed"
            task.reason_code = result.reason_code or "fields_missing"
            task.error_msg = result.error_msg
            self.db.commit()
            return

        # ---- 回填本人档案：只填空字段，不覆盖已有值 ----
        profile = self.db.query(TalentProfile).get(profile_id)
        if not profile:
            task.status = "failed"
            task.reason_code = "profile_missing"
            task.error_msg = "档案已不存在"
            self.db.commit()
            return

        from app.services.talent_service import compute_completeness

        FIELD_MAP = {
            "name": profile.name, "phone": profile.phone, "email": profile.email,
            "city": profile.city, "birth_month": profile.birth_month,
            "highest_edu": profile.highest_edu, "latest_company": profile.latest_company,
            "latest_position": profile.latest_position,
        }
        filled = []
        for key, current in FIELD_MAP.items():
            if (current is None or current == "") and result.fields.get(key):
                setattr(profile, key, result.fields[key])
                filled.append(key)
        if not profile.work_years and result.fields.get("work_years"):
            profile.work_years = Decimal(str(result.fields["work_years"]))
            filled.append("work_years")
        if not profile.has_work_exp and (result.fields.get("latest_company") or result.fields.get("work_years")):
            profile.has_work_exp = 1

        # 结构化经历落子表：与 HR 批量导入一致；已有记录时不覆盖，避免反复上传重复写
        from app.models.talent_work_exp import TalentWorkExp
        from app.models.talent_edu import TalentEdu
        has_work = self.db.query(TalentWorkExp).filter_by(profile_id=profile.id).count() > 0
        if not has_work:
            for i, exp in enumerate(result.fields.get("work_experiences") or []):
                self.db.add(TalentWorkExp(
                    profile_id=profile.id, company=exp["company"],
                    position=exp.get("position"), start_month=exp.get("start_month"),
                    end_month=exp.get("end_month"), sort_no=i,
                ))
        has_edu = self.db.query(TalentEdu).filter_by(profile_id=profile.id).count() > 0
        if not has_edu:
            for edu in result.fields.get("educations") or []:
                self.db.add(TalentEdu(
                    profile_id=profile.id, school=edu.get("school"),
                    degree=edu.get("degree"), start_month=edu.get("start_month"),
                    end_month=edu.get("end_month"),
                ))

        if result.field_confidence:
            merged = dict(profile.field_confidence or {})
            for k, v in result.field_confidence.items():
                merged.setdefault(k, v)
            profile.field_confidence = merged
        profile.parse_confidence = Decimal(str(result.confidence))
        profile.updated_at = datetime.now()

        completeness, missing_l2 = compute_completeness(profile)
        profile.data_completeness = Decimal(str(completeness))
        low = [k for k, v in (result.field_confidence or {}).items() if v < LOW_CONFIDENCE_THRESHOLD]
        if profile.status == "pending_confirm" and not low and not missing_l2:
            profile.status = "active"
        elif profile.status == "pending_confirm" and missing_l2 and not low:
            profile.status = "incomplete"

        task.status = "success"
        task.profile_id = profile.id
        self.db.commit()

        # 标签重算（与批量导入一致）
        try:
            from app.services.tag_service import TagService
            TagService(self.db).recalc_rules(profile, None)
            self.db.commit()
        except Exception:  # noqa: BLE001 - 标签失败不影响上传结果
            self.db.rollback()

    def self_upload_status(self, profile: TalentProfile, task_id: int) -> dict:
        """候选人轮询自己上传的解析任务。只能看本人的，看别人的一律 404。"""
        from app.models.talent_parse_task import TalentParseTask
        from app.models.sys_file import SysFile

        task = self.db.query(TalentParseTask).filter(
            TalentParseTask.id == task_id,
            TalentParseTask.profile_id == profile.id,
        ).first()
        if not task:
            raise AppException(status_code=404, detail="任务不存在", code="40401")

        sf = self.db.query(SysFile).get(task.file_id) if task.file_id else None
        return {
            "taskId": str(task.id),
            "fileName": sf.file_name if sf else "",
            "status": task.status,
            "progress": 1.0 if task.status in ("success", "failed") else 0.5,
            "reasonCode": task.reason_code,
            "errorMsg": task.error_msg,
            "confidence": float(task.confidence) if task.confidence is not None else None,
        }


