import request from './index'

// ============================================================
// M1 角色权限矩阵（接口契约 1.7 / 1.8 + 两个只读支撑端点）
// ============================================================
export interface RoleItem {
  id: string
  code: string
  name: string
  isBuiltin?: boolean
  is_builtin?: boolean
  userCount?: number
  user_count?: number
  dataScope?: { scopeType: string; subjectTypes: string[] } | null
  data_scope?: { scope_type: string; subject_types: string[] } | null
}

export interface PermItem {
  code: string
  name: string
  type: string
}

export interface PermModule {
  module: string
  moduleName: string
  perms: PermItem[]
}

export interface RoleDetail {
  id: string
  code: string
  name: string
  isBuiltin: boolean
  permCodes: string[]
  dataScope: { scopeType: string; subjectTypes: string[] } | null
}

export function listRoles(params: { page?: number; pageSize?: number; keyword?: string } = {}) {
  return request.get<never, { code: number; message: string; data: { list: RoleItem[]; total: number } }>(
    '/roles',
    { params }
  )
}

export function getAllPerms() {
  return request.get<never, { code: number; message: string; data: { modules: PermModule[] } }>(
    '/roles/perms/all'
  )
}

export function getRoleDetail(roleId: string) {
  return request.get<never, { code: number; message: string; data: RoleDetail }>(`/roles/${roleId}`)
}

/** 保存角色权限点 + 数据范围；返回受影响用户数（服务端会清权限缓存）。
 *  注意：契约请求体为 snake_case（perm_codes / data_scope），data_scope 内部仍是 scopeType/subjectTypes */
export function configureRolePerms(
  roleId: string,
  payload: { permCodes: string[]; dataScope: { scopeType: string; subjectTypes: string[] } }
) {
  return request.put<never, { code: number; message: string; data: { affected_users: number } }>(
    `/roles/${roleId}/perms`,
    {
      perm_codes: payload.permCodes,
      data_scope: payload.dataScope,
    }
  )
}
