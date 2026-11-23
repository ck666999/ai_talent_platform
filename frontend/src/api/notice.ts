/**
 * M8 通知 API - 接口契约 76 / 77
 */
import request from '@/api/index'

export interface Notice {
  id: string
  type: 'instant' | 'daily_digest' | 'system'
  title: string
  content: string | null
  linkUrl: string | null
  channel: string
  read: boolean
  createdAt: string | null
}

export interface NoticeListData {
  list: Notice[]
  total: number
  page: number
  pageSize: number
  unread: number
  keepDays: number
}

export interface NoticeSettings {
  instantEnabled: boolean
  dailyDigestEnabled: boolean
  instantLockedReason: string
  digestTime: string
  keepDays: number
}

export function listNotices(params?: { type?: string; unreadOnly?: boolean; page?: number; pageSize?: number }) {
  return request.get<never, { code: number; message: string; data: NoticeListData }>('/notices', { params })
}

export function markRead(noticeId?: string) {
  return request.post<never, { code: number; message: string; data: { marked: number; unread: number } }>(
    '/notices/read',
    {},
    { params: noticeId ? { noticeId } : {} }
  )
}

export function getNoticeSettings() {
  return request.get<never, { code: number; message: string; data: NoticeSettings }>('/notices/settings')
}

export function updateNoticeSettings(payload: { dailyDigestEnabled?: boolean; instantEnabled?: boolean }) {
  return request.put<never, { code: number; message: string; data: NoticeSettings }>(
    '/notices/settings',
    payload
  )
}
