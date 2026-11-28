/**
 * 候选人 H5 API - 独立于员工端 axios 实例
 *
 * 原因：共享实例的 401 拦截会跳员工登录页、注入的是员工 token；
 * 候选人凭据是 scope=candidate 的临时 token，存 sessionStorage（2 小时有效），
 * 关掉页面即丢，不需要长期保存。
 */
import axios from 'axios'

const service = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '/api/v1',
  timeout: 30000,
})

service.interceptors.request.use((config) => {
  const token = sessionStorage.getItem('h5_access_token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

/** 与员工端一致的统一响应壳 */
export interface H5Response<T> {
  code: number
  message: string
  data: T
}

const unwrap = (code: unknown): number => {
  const n = Number(code)
  return Number.isFinite(n) ? n : 0
}

service.interceptors.response.use(
  (response) => {
    const res = response.data
    if (unwrap(res.code) !== 0) {
      return Promise.reject(new Error(res.message || '请求失败'))
    }
    return res
  },
  (error) => {
    const msg = error?.response?.data?.message || error.message || '请求失败'
    return Promise.reject(Object.assign(new Error(msg), { status: error?.response?.status }))
  }
)

export interface H5TokenResult {
  access_token: string
  expires_in: number
  profile_id: string
  name: string
  phone_masked: string
}

export interface H5Fillable {
  email: string | null
  city: string | null
  gender: string | null
  birthMonth: string | null
  highestEdu: string | null
  major: string | null
  gradMonth: string | null
  latestCompany: string | null
  latestPosition: string | null
  workYears: number | null
  industry: string | null
  position: string | null
  expectCity: string | null
  availableDate: string | null
}

export interface H5Profile {
  profileId: string
  purpose: 'fill_profile' | 'upload_resume' | string
  name: string
  phoneMasked: string
  status: string
  highestEdu: string | null
  major: string | null
  latestCompany: string | null
  latestPosition: string | null
  workYears: number | null
  city: string | null
  completeness: number | null
  dataAsOf: string | null
  fillable: H5Fillable
}

/** H5 补录请求：分组结构与 PC 端 2.6 一致，只提交变更字段 */
export interface H5FillPayload {
  basic?: {
    email?: string
    city?: string
    gender?: string
    birthMonth?: string
    highestEdu?: string
    major?: string
    gradMonth?: string
  }
  work?: {
    latestCompany?: string
    latestPosition?: string
    workYears?: string
    industry?: string
  }
  expectation?: {
    position?: string
    city?: string
    availableDate?: string
  }
}

export interface H5FillResult {
  version: number
  completeness: number
  status: string
  missingL2?: string[]
  updatedFields: string[]
}

export interface H5UploadResult {
  batchId: string
  accepted: number
  rejected: number
  rejectedList: { fileName: string; reason: string; message: string }[]
  tasks: { taskId: string; fileName: string }[]
}

export interface H5UploadStatus {
  taskId: string
  fileName: string
  status: 'pending' | 'parsing' | 'success' | 'failed'
  progress: number
  reasonCode: string | null
  errorMsg: string | null
  confidence: number | null
}

export interface H5SmsSendResult {
  sent: boolean
  expiresIn: number
  resendAfter: number
}

export function sendSmsCode(data: { inviteToken: string; phone: string }) {
  return service.post<never, H5Response<H5SmsSendResult>>('/h5/sms/send', data)
}

export function exchangeToken(data: { inviteToken: string; phone: string; smsCode: string }) {
  return service.post<never, H5Response<H5TokenResult>>('/h5/token', data)
}

export function getH5Profile() {
  return service.get<never, H5Response<H5Profile>>('/h5/profile')
}

export function saveH5Profile(payload: H5FillPayload) {
  return service.put<never, H5Response<H5FillResult>>('/h5/profile', payload)
}

export function h5Upload(files: File[]) {
  const form = new FormData()
  files.forEach((f) => form.append('files', f))
  return service.post<never, H5Response<H5UploadResult>>('/h5/upload', form, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
}

export function getH5UploadStatus(taskId: string) {
  return service.get<never, H5Response<H5UploadStatus>>(`/h5/upload/${taskId}`)
}

export function saveH5Token(token: string) {
  sessionStorage.setItem('h5_access_token', token)
}

export function loadH5Token(): string | null {
  return sessionStorage.getItem('h5_access_token')
}

export function clearH5Token() {
  sessionStorage.removeItem('h5_access_token')
}
