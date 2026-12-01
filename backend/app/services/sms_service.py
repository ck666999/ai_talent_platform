"""
短信验证码服务 - H5 候选人邀请验证

- 库里只存加盐哈希（sha256(salt + code)），不存明文验证码
- 开发/测试环境把明文写到 dev_code，供系统「短信消息」页查看；
  生产环境 dev_code 恒为 NULL，展示正文也不含明文
- provider=mock 时只落本地消息表，不调用外部短信网关
"""
import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy.orm import Session

from app.core.config import settings
from app.exceptions import AppException
from app.models.candidate_invite import CandidateInvite
from app.models.sms_message import SmsMessage
from app.models.talent_profile import TalentProfile
from app.utils.masking import mask_phone

SCENE = "h5_invite_verify"


class SmsService:
    def __init__(self, db: Session):
        self.db = db

    @staticmethod
    def _hash(code: str, salt: str) -> str:
        return hashlib.sha256(f"{salt}{code}".encode("utf-8")).hexdigest()

    def _dispatch(self, phone: str, content: str) -> dict:
        """发送短信。mock 只落表；真实网关在此接服务商 SDK。"""
        provider = (settings.SMS_PROVIDER or "mock").strip().lower()
        if provider == "mock":
            return {"sent": True, "provider_msg_id": f"mock-{secrets.token_hex(8)}", "fail_reason": None}
        return {
            "sent": False,
            "provider_msg_id": None,
            "fail_reason": f"短信网关 {provider} 尚未实现",
        }

    def send_code(self, invite: CandidateInvite, phone: str) -> dict:
        """为一条有效邀请生成验证码，并写入短信消息表。"""
        now = datetime.now()
        resend_after = max(1, int(settings.SMS_RESEND_SECONDS))
        ttl = max(30, int(settings.SMS_CODE_TTL))

        last = (
            self.db.query(SmsMessage)
            .filter(
                SmsMessage.scene == SCENE,
                SmsMessage.invite_id == invite.id,
                SmsMessage.created_at >= now - timedelta(seconds=resend_after),
            )
            .order_by(SmsMessage.created_at.desc())
            .first()
        )
        if last:
            left = max(1, int(resend_after - (now - last.created_at).total_seconds()))
            raise AppException(status_code=429, detail=f"验证码发送过于频繁，请 {left} 秒后重试", code="42901")

        hour_count = (
            self.db.query(SmsMessage.id)
            .filter(
                SmsMessage.scene == SCENE,
                SmsMessage.phone == phone,
                SmsMessage.created_at >= now - timedelta(hours=1),
            )
            .count()
        )
        if hour_count >= max(1, int(settings.SMS_MAX_PER_HOUR)):
            raise AppException(status_code=429, detail="该手机号 1 小时内发送次数过多，请稍后再试", code="42902")

        code = f"{secrets.randbelow(1000000):06d}"
        salt = secrets.token_hex(8)
        reveal = settings.APP_ENV != "production" and settings.SMS_DEV_SHOW_CODE
        shown_code = code if reveal else "******"
        display_content = f"【{settings.APP_NAME}】您的验证码是 {shown_code}，{ttl // 60} 分钟内有效，请勿转发。"
        real_content = f"【{settings.APP_NAME}】您的验证码是 {code}，{ttl // 60} 分钟内有效，请勿转发。"

        # 新码发出即作废旧码，避免同一邀请存在多个可用验证码
        self.db.query(SmsMessage).filter(
            SmsMessage.scene == SCENE,
            SmsMessage.invite_id == invite.id,
            SmsMessage.status == "sent",
        ).update({"status": "revoked"}, synchronize_session=False)

        result = self._dispatch(phone, real_content)
        profile = self.db.get(TalentProfile, invite.profile_id)
        row = SmsMessage(
            tenant_id=invite.tenant_id,
            scene=SCENE,
            phone=phone,
            phone_masked=mask_phone(phone),
            invite_id=invite.id,
            profile_id=invite.profile_id,
            candidate_name=profile.name if profile else None,
            content=display_content,
            code_salt=salt,
            code_hash=self._hash(code, salt),
            dev_code=code if reveal else None,
            status="sent" if result["sent"] else "failed",
            attempts=0,
            expires_at=now + timedelta(seconds=ttl),
            provider=(settings.SMS_PROVIDER or "mock").strip().lower(),
            provider_msg_id=result.get("provider_msg_id"),
            fail_reason=result.get("fail_reason"),
        )
        self.db.add(row)
        self.db.commit()

        if not result["sent"]:
            raise AppException(status_code=502, detail="短信发送失败，请稍后重试", code="50201")
        return {"sent": True, "expiresIn": ttl, "resendAfter": resend_after}

    def verify_code(self, invite: CandidateInvite, phone: str, code: str) -> SmsMessage:
        """校验当前邀请的最新有效验证码；成功后置为 verified。"""
        now = datetime.now()
        row = (
            self.db.query(SmsMessage)
            .filter(
                SmsMessage.scene == SCENE,
                SmsMessage.invite_id == invite.id,
                SmsMessage.phone == phone,
                SmsMessage.status == "sent",
            )
            .order_by(SmsMessage.id.desc())
            .first()
        )
        if row is None:
            raise AppException(status_code=401, detail="验证码已失效，请重新获取", code="40105")
        if row.expires_at <= now:
            row.status = "expired"
            self.db.commit()
            raise AppException(status_code=401, detail="验证码已过期，请重新获取", code="40105")
        if (row.attempts or 0) >= max(1, int(settings.SMS_MAX_ATTEMPTS)):
            row.status = "failed"
            self.db.commit()
            raise AppException(status_code=429, detail="验证码尝试次数过多，请重新获取", code="42903")

        if not secrets.compare_digest(self._hash(code or "", row.code_salt), row.code_hash):
            row.attempts = (row.attempts or 0) + 1
            if row.attempts >= max(1, int(settings.SMS_MAX_ATTEMPTS)):
                row.status = "failed"
            self.db.commit()
            raise AppException(status_code=401, detail="验证码错误", code="40103")

        row.status = "verified"
        row.used_at = now
        self.db.commit()
        return row

    def list_messages(
        self,
        page: int = 1,
        page_size: int = 20,
        phone: Optional[str] = None,
        status: Optional[str] = None,
        scene: Optional[str] = None,
        invite_id: Optional[int] = None,
    ) -> dict:
        """系统短信消息页：只返回脱敏手机号，开发环境可返回 dev_code。"""
        q = self.db.query(SmsMessage)
        if phone:
            q = q.filter(SmsMessage.phone == phone)
        if status:
            q = q.filter(SmsMessage.status == status)
        if scene:
            q = q.filter(SmsMessage.scene == scene)
        if invite_id:
            q = q.filter(SmsMessage.invite_id == invite_id)

        total = q.count()
        rows = (
            q.order_by(SmsMessage.created_at.desc(), SmsMessage.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )
        reveal = settings.APP_ENV != "production" and settings.SMS_DEV_SHOW_CODE
        return {
            "list": [
                {
                    "id": str(r.id),
                    "scene": r.scene,
                    "phoneMasked": r.phone_masked,
                    "candidateName": r.candidate_name,
                    "inviteId": str(r.invite_id) if r.invite_id else None,
                    "content": r.content,
                    "status": r.status,
                    "attempts": r.attempts,
                    "provider": r.provider,
                    "failReason": r.fail_reason,
                    "devCode": r.dev_code if reveal else None,
                    "createdAt": r.created_at.isoformat() + "+08:00" if r.created_at else None,
                    "expiresAt": r.expires_at.isoformat() + "+08:00" if r.expires_at else None,
                    "usedAt": r.used_at.isoformat() + "+08:00" if r.used_at else None,
                }
                for r in rows
            ],
            "total": total,
            "page": page,
            "pageSize": page_size,
            "revealCode": bool(reveal),
        }
