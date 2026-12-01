/**
 * M4 数据决策问数 API - 接口契约 3.4（8 个接口）
 *
 * 降级说明：本期不接入 LLM，问数按预置指标规则匹配，接口契约与后端一一对应，
 * 接入 LLM 后只需替换服务层逻辑，前端无需改动。
 */
import type { AxiosResponse } from 'axios'
import request from '@/api/index'

export interface BiMetric {
  code: string
  name: string
  groupCode: string
  caliber: string
  visibleScope: string
  sortNo: number
}

export interface BiMetricGroup {
  groupCode: string
  metrics: BiMetric[]
}

export interface BiMetricsData {
  metrics: BiMetric[]
  groups: BiMetricGroup[]
  total: number
}

export interface BiAskData {
  sessionId: string
  question: string
  refused: boolean
  refuseCode?: string
  message?: string
  metricCode?: string
  metricName?: string
  caliber?: string
  data: any[]
  rowCount: number
  latencyMs: number
  groupBy: boolean
}

export interface BiTaskResult {
  taskId: string
  status: string
  message: string
}

export interface BiReportItem {
  id: string
  templateId?: string
  period: string
  generatedBy?: string
  createdAt: string | null
  hasFile: boolean
}

export interface BiReportData {
  reportId: string
  period: string
  status: string
  generatedAt: string | null
}

export function listMetrics() {
  return request.get<never, { code: number; message: string; data: BiMetricsData }>(
    '/bi/metrics'
  )
}

export function setMetricScope(metricCode: string, scope: string) {
  return request.put<never, { code: number; message: string; data: any }>(
    `/bi/metrics/${metricCode}/scope`,
    {},
    { params: { scope } }
  )
}

export function biAsk(question: string, sessionId?: string) {
  return request.post<never, { code: number; message: string; data: BiAskData }>(
    '/bi/ask',
    {},
    { params: { question, sessionId } }
  )
}

export function biFollowup(sessionId: string, question: string) {
  return request.post<never, { code: number; message: string; data: BiAskData }>(
    `/bi/ask/${sessionId}/followup`,
    {},
    { params: { question } }
  )
}

export function getTaskResult(taskId: string) {
  return request.get<never, { code: number; message: string; data: BiTaskResult }>(
    `/bi/tasks/${taskId}`
  )
}

export function generateReport(templateId?: number, period?: string) {
  return request.post<never, { code: number; message: string; data: BiReportData }>(
    '/bi/reports/generate',
    {},
    { params: { templateId, period } }
  )
}

export function listReports() {
  return request.get<never, { code: number; message: string; data: { list: BiReportItem[]; total: number } }>(
    '/bi/reports'
  )
}

export function exportReport(reportId: number) {
  return request.get<never, { code: number; message: string; data: any }>(
    `/bi/reports/${reportId}/export`
  )
}

/** 导出报告为 Excel（.xlsx 二进制流） */
export function exportReportXlsx(reportId: number) {
  return request.get<never, AxiosResponse>(
    `/bi/reports/${reportId}/export`,
    { params: { format: 'xlsx' }, responseType: 'blob' }
  )
}
