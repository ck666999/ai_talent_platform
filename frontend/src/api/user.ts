/**
 * 用户管理 API - 对应接口契约 1.4-1.6 及 1.6.1
 * GET /users, POST /users, PUT /users/{id}, DELETE /users/{id}
 */
import request from '@/api/index'

export interface UserItem {
  id: string
  username: string
  real_name: string
  phone: string | null
  email: string | null
  dept_id: string | null
  dept_name: string | null
  profile_id: string | null
  profile_name: string | null
  roles: Array<{ code: string; name: string }>
  status: string
  last_login_at: string | null
}

/** 可绑定档案（下拉选项） */
export interface BindableProfile {
  id: string
  name: string
  subject_type: string
  status: string
  dept_id: string | null
  company: string | null
  position: string | null
  bound: boolean
}

export interface UserListRequest {
  page: number
  page_size: number
  keyword?: string
  dept_id?: string
  role_code?: string
  status?: string
}

export interface UserListResponseData {
  list: UserItem[]
  total: number
  page: number
  page_size: number
}

export interface UserCreateRequest {
  username: string
  real_name: string
  phone?: string
  email?: string
  dept_id: string
  profile_id?: string
  role_codes: string[]
  init_password?: string
  force_change_pwd?: boolean
}

export interface UserCreateResponseData {
  id: string
  init_password: string
}

export interface UserUpdateRequest {
  real_name?: string
  phone?: string
  email?: string
  dept_id?: string
  profile_id?: string | null
  role_codes?: string[]
  status?: string
}

/**
 * 列出可绑定的档案（仅管理员 user:write；未占用 + 当前账号已绑定的）
 */
export function listBindableProfiles() {
  return request.get<never, { code: number; message: string; data: { list: BindableProfile[] } }>('/users/bindable-profiles')
}

/**
 * 获取用户列表（后端契约参数为 snake_case）
 */
export function listUsers(params: UserListRequest) {
  return request.get<never, { code: number; message: string; data: UserListResponseData; trace_id?: string }>('/users', {
    params,
  })
}

/**
 * 新建用户
 */
export function createUser(data: UserCreateRequest) {
  return request.post<never, { code: number; message: string; data: UserCreateResponseData; trace_id?: string }>('/users', data)
}

/**
 * 编辑用户
 */
export function updateUser(userId: string | number, data: UserUpdateRequest) {
  return request.put<never, { code: number; message: string; data: null; trace_id?: string }>(`/users/${userId}`, data)
}

export interface UserDeleteResult {
  id: string
  username: string
  revoked_roles: number
  status: string
  deleted_at: string
}

/**
 * 删除用户（契约 1.6.1）：软删除 + 立即禁用 + 剥离角色
 */
export function deleteUser(userId: string | number) {
  return request.delete<never, { code: number; message: string; data: UserDeleteResult; trace_id?: string }>(`/users/${userId}`)
}