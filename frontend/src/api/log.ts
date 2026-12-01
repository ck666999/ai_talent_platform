import request from './index'

// ============================================================
// M1 操作日志（接口契约 1.12，GET /logs）
// 注意：查询参数为 snake_case（page_size / start_at / end_at / user_id）
// ============================================================
export interface OperationLogItem {
  id: string
  createdAt: string
  userId?: string | null
  userName?: string | null
  userRole?: string | null
  action: string
  module: string
  targetType?: string | null
  targetId?: string | null
  result: string
  ip?: string | null
  ua?: string | null
  traceId?: string | null
}

export interface LogListData {
  list: OperationLogItem[]
  total: number
  page: number
  page_size?: number
  pageSize?: number
}

export function listLogs(params: {
  page?: number
  pageSize?: number
  startAt?: string
  endAt?: string
  userId?: string
  action?: string
  module?: string
  result?: string
}) {
  return request.get<never, { code: number; message: string; data: LogListData }>('/logs', {
    params: {
      page: params.page,
      page_size: params.pageSize,
      start_at: params.startAt,
      end_at: params.endAt,
      user_id: params.userId,
      action: params.action,
      module: params.module,
      result: params.result,
    },
  })
}
