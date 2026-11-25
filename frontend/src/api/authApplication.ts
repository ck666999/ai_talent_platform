/**
 * M1 权限审批流 API - 申请单提交/列表/审批/撤销
 */
import request from '@/api/index'

export type ApplicationStatus = 'pending' | 'approved' | 'rejected' | 'cancelled'

export interface AuthApplicationItem {
  id: string
  applicantUserId: string
  applicantName: string
  requestRoleId: string
  requestRoleCode: string
  requestRoleName: string
  reason: string
  status: ApplicationStatus
  approverName: string | null
  opinion: string | null
  decidedAt: string | null
  createdAt: string | null
}

export interface ApplicationList {
  list: AuthApplicationItem[]
  total: number
  page: number
  pageSize: number
}

export interface RoleOption {
  id: string
  code: string
  name: string
}

export const authApplicationApi = {
  /** 可申请角色选项（内置角色，不含系统管理员） */
  selectableRoles() {
    return request.get<never, { code: number; message: string; data: { list: RoleOption[] } }>(
      '/auth-applications/roles/selectable',
    )
  },

  /** 提交申请（auth:apply） */
  apply(roleId: string, reason: string) {
    return request.post<never, { code: number; message: string; data: AuthApplicationItem }>(
      '/auth-applications',
      { role_id: roleId, reason },
    )
  },

  /** 列表：scope=mine 本人 / all 审批视图（需 auth:approve） */
  list(params: { scope: 'mine' | 'all'; status?: ApplicationStatus; page?: number; pageSize?: number }) {
    return request.get<never, { code: number; message: string; data: ApplicationList }>(
      '/auth-applications',
      { params },
    )
  },

  approve(id: string, opinion?: string) {
    return request.post<never, { code: number; message: string; data: AuthApplicationItem }>(
      `/auth-applications/${id}/approve`,
      { opinion },
    )
  },

  reject(id: string, opinion: string) {
    return request.post<never, { code: number; message: string; data: AuthApplicationItem }>(
      `/auth-applications/${id}/reject`,
      { opinion },
    )
  },

  cancel(id: string) {
    return request.post<never, { code: number; message: string; data: AuthApplicationItem }>(
      `/auth-applications/${id}/cancel`,
    )
  },
}
