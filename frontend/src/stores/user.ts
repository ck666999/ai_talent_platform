/**
 * 用户状态管理 - Pinia
 * 存储登录态、权限点 perms、角色、部门等信息
 *
 * userInfo 也落 localStorage：刷新页面后若只剩 token、perms 为空，
 * 路由守卫会把人踢回工作台——表现为「一点击菜单就跳回首页」。
 * 前端权限只用于决定「显示什么」，真正的拦截在后端，落盘无安全风险。
 */
import { defineStore } from 'pinia'
import { login as loginApi, logout as logoutApi } from '@/api/auth'
import { ElMessage } from 'element-plus'

export interface UserInfo {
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

export interface UserState {
  token: string | null
  refreshToken: string | null
  userInfo: UserInfo | null
}

function readUserInfo(): UserInfo | null {
  try {
    const raw = localStorage.getItem('userInfo')
    return raw ? (JSON.parse(raw) as UserInfo) : null
  } catch {
    return null
  }
}

export const useUserStore = defineStore('user', {
  state: (): UserState => ({
    token: localStorage.getItem('token') || null,
    refreshToken: localStorage.getItem('refreshToken') || null,
    userInfo: readUserInfo(),
  }),

  getters: {
    isLoggedIn: (state) => !!state.token,
    perms: (state) => state.userInfo?.perms || [],
    roleCode: (state) => state.userInfo?.role_code || null,
    deptId: (state) => state.userInfo?.dept_id || null,
    dataScope: (state) => state.userInfo?.data_scope || null,
    displayName: (state) => state.userInfo?.name || state.userInfo?.username || '未登录',
  },

  actions: {
    async login(username: string, password: string) {
      try {
        const res = await loginApi({ username, password })
        const data = res.data
        // 后端返回 snake_case，这里不做驼峰映射，避免两套命名混用
        this.token = data.access_token
        this.refreshToken = data.refresh_token
        this.userInfo = data.user
        localStorage.setItem('token', data.access_token)
        localStorage.setItem('refreshToken', data.refresh_token)
        localStorage.setItem('userInfo', JSON.stringify(data.user))
        return true
      } catch {
        return false
      }
    },

    async logout() {
      try {
        await logoutApi()
      } catch {
        // 忽略登出错误，强制清理本地状态
      }
      this.clearAuth()
      ElMessage.success('已退出登录')
    },

    /** 只清本地态，不弹提示（供 401 拦截器调用） */
    clearAuth() {
      this.token = null
      this.refreshToken = null
      this.userInfo = null
      localStorage.removeItem('token')
      localStorage.removeItem('refreshToken')
      localStorage.removeItem('userInfo')
    },

    hasPerm(perm: string) {
      return this.perms.includes(perm)
    },

    /** 任一命中即可，用于「两个权限都能看这个菜单」的场景 */
    hasAnyPerm(perms: string[]) {
      return perms.some((p) => this.perms.includes(p))
    },
  },
})
