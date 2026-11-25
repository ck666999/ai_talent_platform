"""
权限申请单模型 - M1 补充（审批流闭环）

设计要点：
- 一张申请单对应「申请人 → 目标角色」的一次变更请求；
- 审批通过由服务层写 sys_user_role 生效（权限每请求实时查库，无需重登）；
- 状态机：pending → approved | rejected（审批人操作）；pending → cancelled（申请人撤销）；
- 不做软删除：驳回/撤销记录保留，供审计与「拒绝理由」回显。
"""
from sqlalchemy import Column, Integer, String, ForeignKey, DateTime, func
from sqlalchemy.orm import relationship
from app.db.base import Base


class AuthApplication(Base):
    __tablename__ = "auth_application"

    id = Column(Integer, primary_key=True, autoincrement=True)
    tenant_id = Column(Integer, default=1, nullable=False, index=True)
    applicant_user_id = Column(Integer, ForeignKey("sys_user.id"), nullable=False, index=True)
    request_role_id = Column(Integer, ForeignKey("sys_role.id"), nullable=False)
    reason = Column(String(256), nullable=False, comment="申请理由")
    status = Column(String(16), default="pending", nullable=False, index=True,
                    comment="pending|approved|rejected|cancelled")
    approver_user_id = Column(Integer, ForeignKey("sys_user.id"), nullable=True)
    opinion = Column(String(256), nullable=True, comment="审批意见（驳回时必填）")
    decided_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)

    applicant = relationship("SysUser", foreign_keys=[applicant_user_id])
    request_role = relationship("SysRole", foreign_keys=[request_role_id])
    approver = relationship("SysUser", foreign_keys=[approver_user_id])

    def __repr__(self):
        return f"<AuthApplication(id={self.id}, applicant={self.applicant_user_id}, role={self.request_role_id}, status={self.status})>"
