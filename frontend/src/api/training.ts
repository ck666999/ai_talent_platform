/**
 * M6 培训履历 API - 接口契约 3.9
 *
 * 本期降级为「培训履历记录」（甲方暂无课程库）：
 * 员工自填 → HR/上级确认生效；学时区分「申报」与「已校验」，报表不得混算（M6.7）
 */
import request from '@/api/index'

export interface TrainingRecordItem {
  id: string
  profileId: string
  profileName: string | null
  name: string
  provider: string | null
  startDate: string | null
  endDate: string | null
  /** 已校验学时（系统内嵌播放器上报，员工不可自填） */
  verifiedHours: number | null
  /** 申报学时（外链/线下，需人工核验） */
  declaredHours: number | null
  dimCode: string | null
  status: string
  createdAt: string | null
}

export interface TrainingListData {
  list: TrainingRecordItem[]
  total: number
  page: number
  pageSize: number
}

export interface TrainingRecordCreate {
  name: string
  provider?: string
  startDate?: string
  endDate?: string
  hours?: number
  certFileId?: string
  dimCode?: string
}

export function listTrainingRecords(params: {
  profileId?: string
  page?: number
  pageSize?: number
}) {
  return request.get<never, { code: number; message: string; data: TrainingListData }>(
    '/training/records',
    { params }
  )
}

export function createTrainingRecord(payload: TrainingRecordCreate) {
  return request.post<never, { code: number; message: string; data: { id: string; status: string } }>(
    '/training/records',
    payload
  )
}

export function confirmTrainingRecord(recordId: string | number, status: 'active' | 'revoked') {
  return request.post<never, { code: number; message: string; data: { id: string; status: string } }>(
    `/training/records/${recordId}/confirm`,
    { status }
  )
}
