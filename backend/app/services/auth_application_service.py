"""
权限申请单服务 - M1 审批流闭环

状态机：pending → approved | rejected（审批人）；pending → cancelled（申请人本人）。
审批通过即写 sys_user_role 生效：权限点每请求实时查库（deps.require_perm），
角色变更对已登录会话下一个请求即刻生效，无需重登。
"""
from datetime import datetime
from typing import Optional

from sqlalchemy.orm import Session

from app.exceptions import AppException
from app.models.auth_application import AuthApplication
from app.models.sys_role import SysRole
from app.models.sys_user import SysUser
from app.models.sys_user_role import SysUserRole


class AuthApplicationService:
    def __init__(self, db: Session):
        self.db = db

    # ---------- 提交申请 ----------
    def apply(self, current_user: SysUser, role_id: int, reason: str) -> dict:
        role = self.db.query(SysRole).filter(SysRole.id == role_id).first()
        if role is None:
            raise AppException(status_code=404, detail="目标角色不存在", code="40401")
        # 防重复：同一人对同一角色存在 pending 申请时拒绝再提
        dup = (
            self.db.query(AuthApplication)
            .filter(
                AuthApplication.applicant_user_id == current_user.id,
                AuthApplication.request_role_id == role_id,
                AuthApplication.status == "pending",
            )
            .first()
        )
        if dup:
            raise AppException(
                status_code=409, detail="已存在同角色的待审批申请，请等待审批结果", code="40901"
            )
        app_row = AuthApplication(
            tenant_id=current_user.tenant_id,
            applicant_user_id=current_user.id,
            request_role_id=role_id,
            reason=reason,
            status="pending",
        )
        self.db.add(app_row)
        self.db.commit()
        self.db.refresh(app_row)
        return self._to_item(app_row)

    # ---------- 列表 ----------
    def list(self, scope: str, current_user_id: int, status: Optional[str], page: int, page_size: int) -> dict:
        q = self.db.query(AuthApplication)
        if scope == "mine":
            q = q.filter(AuthApplication.applicant_user_id == current_user_id)
        # scope=all 由路由层 require_perm("auth:approve") 保证
        if status:
            q = q.filter(AuthApplication.status == status)
        total = q.count()
        rows = (
            q.order_by(AuthApplication.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )
        return {
            "list": [self._to_item(r) for r in rows],
            "total": total,
            "page": page,
            "pageSize": page_size,
        }

    # ---------- 审批 ----------
    def decide(self, app_id: int, current_user: SysUser, action: str, opinion: Optional[str]) -> dict:
        row = self.db.query(AuthApplication).filter(AuthApplication.id == app_id).first()
        if row is None:
            raise AppException(status_code=404, detail="申请单不存在", code="40401")
        if row.status != "pending":
            raise AppException(status_code=409, detail="该申请已处理，不可重复审批", code="40902")
        if row.applicant_user_id == current_user.id:
            raise AppException(status_code=403, detail="不能审批本人提交的申请", code="40300")

        if action == "approve":
            self._grant_role(row.applicant_user_id, row.request_role_id)
            row.status = "approved"
        elif action == "reject":
            if not opinion:
                raise AppException(status_code=400, detail="驳回必须填写审批意见", code="40001")
            row.status = "rejected"
        else:
            raise AppException(status_code=400, detail="未知审批动作", code="40002")

        row.approver_user_id = current_user.id
        row.opinion = opinion
        row.decided_at = datetime.now()
        self.db.commit()
        self.db.refresh(row)
        return self._to_item(row)

    # ---------- 撤销（申请人本人） ----------
    def cancel(self, app_id: int, current_user: SysUser) -> dict:
        row = self.db.query(AuthApplication).filter(AuthApplication.id == app_id).first()
        if row is None:
            raise AppException(status_code=404, detail="申请单不存在", code="40401")
        if row.applicant_user_id != current_user.id:
            raise AppException(status_code=403, detail="只能撤销本人提交的申请", code="40300")
        if row.status != "pending":
            raise AppException(status_code=409, detail="仅待审批的申请可撤销", code="40903")
        row.status = "cancelled"
        row.decided_at = datetime.now()
        self.db.commit()
        self.db.refresh(row)
        return self._to_item(row)

    # ---------- 内部 ----------
    def _grant_role(self, user_id: int, role_id: int) -> None:
        """授予角色（幂等：已有则跳过）"""
        exists = (
            self.db.query(SysUserRole)
            .filter(SysUserRole.user_id == user_id, SysUserRole.role_id == role_id)
            .first()
        )
        if not exists:
            self.db.add(SysUserRole(user_id=user_id, role_id=role_id))

    def _to_item(self, r: AuthApplication) -> dict:
        applicant = self.db.query(SysUser).filter(SysUser.id == r.applicant_user_id).first()
        approver = (
            self.db.query(SysUser).filter(SysUser.id == r.approver_user_id).first()
            if r.approver_user_id
            else None
        )
        role = self.db.query(SysRole).filter(SysRole.id == r.request_role_id).first()
        return {
            "id": str(r.id),
            "applicantUserId": str(r.applicant_user_id),
            "applicantName": applicant.real_name if applicant else f"用户{r.applicant_user_id}",
            "requestRoleId": str(r.request_role_id),
            "requestRoleCode": role.code if role else "-",
            "requestRoleName": role.name if role else "-",
            "reason": r.reason,
            "status": r.status,
            "approverName": approver.real_name if approver else None,
            "opinion": r.opinion,
            "decidedAt": r.decided_at.isoformat() + "+08:00" if r.decided_at else None,
            "createdAt": r.created_at.isoformat() + "+08:00" if r.created_at else None,
        }
