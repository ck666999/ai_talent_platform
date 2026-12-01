import request from './index'

// ============================================================
// M1 导出中心（接口契约 1.14-1.17 + mine 记录）
// 注意：请求体为 snake_case（export_type / query_params / confirm_token）
// ============================================================
export interface ExportPrepareData {
  fields: string[]
  excluded_fields: string[]
  row_estimate: number
  confirm_token: string
  expires_in: number
}

export interface ExportSubmitData {
  export_id: string
  status: string
}

export interface ExportStatusData {
  export_id: string
  status: string
  row_count: number | null
  file_size: number | null
  download_url: string | null
  expire_at: string | null
}

export interface MyExportItem {
  exportId: string
  exportType: string
  status: string
  rowCount: number | null
  lastError: string | null
  createdAt: string | null
  finishedAt: string | null
  downloadUrl: string | null
}

/** 1.14 导出前置校验：字段清单 + 行数估算 + confirmToken */
export function prepareExport(exportType: string, queryParams: Record<string, any> = {}) {
  return request.post<never, { code: number; message: string; data: ExportPrepareData }>(
    '/export/prepare',
    { export_type: exportType, query_params: queryParams }
  )
}

/** 1.15 提交档案导出（异步） */
export function submitTalentExport(confirmToken: string, queryParams: Record<string, any> = {}) {
  return request.post<never, { code: number; message: string; data: ExportSubmitData }>(
    '/export/talent',
    { confirm_token: confirmToken, query_params: queryParams }
  )
}

/** 1.17 提交操作日志导出（异步，需 log:export） */
export function submitLogExport(confirmToken: string, queryParams: Record<string, any> = {}) {
  return request.post<never, { code: number; message: string; data: ExportSubmitData }>(
    '/export/logs',
    { confirm_token: confirmToken, query_params: queryParams }
  )
}

/** 1.16 查询导出进度，完成返回下载链接 */
export function getExportStatus(exportId: string) {
  return request.get<never, { code: number; message: string; data: ExportStatusData }>(
    `/export/${exportId}`
  )
}

/** 我的导出记录 */
export function listMyExports(params: { page?: number; pageSize?: number } = {}) {
  return request.get<never, { code: number; message: string; data: { list: MyExportItem[]; total: number } }>(
    '/export/mine',
    { params: { page: params.page, page_size: params.pageSize } }
  )
}
