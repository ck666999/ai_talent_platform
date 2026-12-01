/**
 * API 请求层 - axios 实例与统一拦截器
 * 严格遵循接口契约：统一响应 { code, message, data, traceId }
 */
import axios from 'axios'
import { useUserStore } from '@/stores/user'
import { ElMessage } from 'element-plus'

const service = axios.create({
  // 默认走 vite proxy（/api → 127.0.0.1:8010），避免硬编码后端地址
  baseURL: import.meta.env.VITE_API_BASE_URL || '/api/v1',
  timeout: 15000,
  headers: {
    'Content-Type': 'application/json',
  },
})

// 请求拦截器：注入 token
service.interceptors.request.use(
  (config) => {
    const userStore = useUserStore()
    if (userStore.token) {
      config.headers.Authorization = `Bearer ${userStore.token}`
    }
    // 幂等键：创建类接口自动添加
    if (config.method === 'post' || config.method === 'put') {
      config.headers['Idempotency-Key'] =
        config.headers['Idempotency-Key'] || crypto.randomUUID()
    }
    return config
  },
  (error) => Promise.reject(error)
)

/** 后端业务码是字符串（如 "40401"）或 HTTP 码，统一转成数字判断 */
const toCode = (code: unknown): number => {
  const n = Number(code)
  return Number.isFinite(n) ? n : 0
}

// 响应拦截器：统一处理 code/401/403/404/500
service.interceptors.response.use(
  (response) => {
    // 二进制响应（文件下载）直接放行，不做 code 解包
    if (response.config.responseType === 'blob') {
      return response
    }
    const res = response.data
    if (toCode(res.code) !== 0) {
      ElMessage.error(res.message || '请求失败')
      if ([40100, 40101].includes(toCode(res.code))) {
        useUserStore().clearAuth()
        window.location.href = '/login'
      }
      return Promise.reject(new Error(res.message || '请求失败'))
    }
    return res
  },
  (error) => {
    if (error.response) {
      const { status, data } = error.response
      const msg = data?.message
      if (status === 401) {
        ElMessage.error('未登录或会话已过期')
        useUserStore().clearAuth()
        window.location.href = '/login'
      } else if (status === 403) {
        // 403 与 404 都要谨慎提示：不要泄露「这里有什么你看不到」
        ElMessage.error(msg || '无权限访问该资源')
      } else if (status === 404) {
        ElMessage.error(msg || '资源不存在')
      } else if (status >= 500) {
        ElMessage.error('系统内部错误')
      } else {
        ElMessage.error(msg || '请求失败')
      }
    } else {
      ElMessage.error('网络错误，请检查后端服务是否启动')
    }
    return Promise.reject(error)
  }
)

export default service
