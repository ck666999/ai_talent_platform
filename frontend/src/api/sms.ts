/** 系统短信消息 API - 查看 H5 候选人验证码短信记录 */
import request from '@/api/index'

export interface SmsMessage {
  id: string
  scene: string
  phoneMasked: string
  candidateName: string | null
  inviteId: string | null
  content: string
  status: 'sent' | 'verified' | 'expired' | 'failed' | 'revoked'
  attempts: number
  provider: string
  failReason: string | null
  devCode: string | null
  createdAt: string | null
  expiresAt: string | null
  usedAt: string | null
}

export interface SmsMessageListData {
  list: SmsMessage[]
  total: number
  page: number
  pageSize: number
  revealCode: boolean
}

export function listSmsMessages(params?: {
  page?: number
  pageSize?: number
  phone?: string
  status?: string
  scene?: string
}) {
  return request.get<never, { code: number; message: string; data: SmsMessageListData }>(
    '/system/sms-messages',
    { params }
  )
}
