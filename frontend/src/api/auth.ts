/**
 * 认证 API - 对应接口契约 1.1-1.3
 *
 * 注意字段名：后端返回 snake_case（access_token/refresh_token/expires_in），
 * 不是驼峰。之前 store 按驼峰读，登录后 token 恒为 undefined。
 */
import request from '@/api/index'

export interface LoginRequest {
  username: string
  password: string
}

export interface LoginUser {
  id: string
  name: string
  username: string
  role_code: string
  role_name: string
  dept_id: string | null
  dept_name: string | null
  data_scope: string | null
  perms: string[]
}

export interface LoginResponseData {
  access_token: string
  refresh_token: string
  expires_in: number
  user: LoginUser
}

export function login(data: LoginRequest) {
  return request.post<never, { code: number; message: string; data: LoginResponseData }>(
    '/auth/login',
    data
  )
}

export function refreshToken(data: { refreshToken: string }) {
  return request.post<never, { code: number; message: string; data: { access_token: string } }>(
    '/auth/refresh',
    data
  )
}

export function logout() {
  return request.post<never, { code: number; message: string; data: null }>('/auth/logout', {})
}
