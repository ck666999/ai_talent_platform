/**
 * M2 人才档案 API - 接口契约 2.4 / 2.5
 * 列表与详情返回体随角色裁剪，所以字段用可选 + 索引签名承载「不存在」的键
 */
import request from '@/api/index'

export interface TalentListItem {
  id: string
  name: string
  subjectType: string
  status: string
  city: string | null
  latestCompany: string | null
  latestPosition: string | null
  highestEdu: string | null
  major: string | null
  matchGrade: string | null
  updatedAt: string | null
  phoneMasked?: string
}

export interface TalentListData {
  list: TalentListItem[]
  total: number
  page: number
  pageSize: number
}

export function listTalent(params: {
  page?: number
  pageSize?: number
  subjectType?: string
  status?: string
  deptId?: string
  keyword?: string
  edu?: string
}) {
  return request.get<never, { code: number; message: string; data: TalentListData }>('/talent', { params })
}

export function getTalent(id: string) {
  return request.get<never, { code: number; message: string; data: Record<string, any> }>(`/talent/${id}`)
}

export function confirmFields(id: string, payload: { fields?: any[]; acceptAllAbove?: number }) {
  return request.post<never, { code: number; message: string; data: any }>(
    `/talent/${id}/confirm`,
    payload
  )
}

// ============================================================
// 2.6 编辑档案（乐观锁：version 不匹配返回 40904）
// 入参分组与后端 TalentUpdateRequest 一致，字段用 camelCase
// expectation.city 由后端映射到 expect_city，不会覆盖 basic.city
// ============================================================
export interface TalentUpdatePayload {
  version: number
  basic?: {
    phone?: string
    email?: string
    city?: string
    gender?: string
    birthMonth?: string
    highestEdu?: string
    major?: string
    gradMonth?: string
    addressCity?: string
    addressDistrict?: string
  }
  expectation?: {
    position?: string
    city?: string
    salaryMin?: string
    salaryMax?: string
    availableDate?: string
  }
  work?: {
    latestCompany?: string
    latestPosition?: string
    workYears?: string
    industry?: string
  }
  remark?: string
}

export function updateProfile(id: string, payload: TalentUpdatePayload) {
  return request.put<never, { code: number; message: string; data: { version: number } }>(
    `/talent/${id}`,
    payload
  )
}

// ============================================================
// 2.16 候选人转员工（单向 candidate→employee；不自动建账号/分配角色）
// 幂等：已是员工时 alreadyEmployee=true，不重复写日志/升版本
// ============================================================
export function convertToEmployee(id: string) {
  return request.post<never, {
    code: number
    message: string
    data: { profileId: string; subjectType: string; version: number; alreadyEmployee: boolean }
  }>(`/talent/${id}/convert-to-employee`)
}

// ============================================================
// M2 批量导入（接口契约 2.1 / 2.2 / 2.3）
// ============================================================
export interface ImportCreateData {
  batchId: string
  taskId: string | null
  accepted: number
  rejected: number
  rejectedList: Array<{ fileName: string; reason: string; message: string }>
}

export interface ImportFailedItem {
  fileName: string
  reasonCode: string
  message: string
  taskId: string
}

export interface ImportBatchStatus {
  batchId: string
  batchName: string | null
  /** pending | processing | completed | partial_failed */
  status: string
  total: number
  success: number
  pendingConfirm: number
  failed: number
  progress: number
  estimatedSecondsLeft: number
  failedList: ImportFailedItem[]
}

/** 上传简历：multipart，后端 202 受理后异步解析，前端用 batchId 轮询 */
export function importResumes(form: {
  batchName: string
  subjectType: string
  files: File[]
}) {
  const fd = new FormData()
  fd.append('batchName', form.batchName)
  fd.append('subjectType', form.subjectType)
  form.files.forEach((f) => fd.append('files', f, f.name))
  return request.post<never, { code: number; message: string; data: ImportCreateData }>(
    '/talent/import',
    fd,
    { headers: { 'Content-Type': 'multipart/form-data' }, timeout: 120000 }
  )
}

export function getImportBatch(batchId: string) {
  return request.get<never, { code: number; message: string; data: ImportBatchStatus }>(
    `/talent/import/${batchId}`
  )
}

export function retryParse(taskId: string) {
  return request.post<never, { code: number; message: string; data: { status: string; retryCount: number } }>(
    `/talent/parse/${taskId}/retry`
  )
}

// ============================================================
// M2 查重与合并（接口契约 2.9 / 2.10 / 2.11）
// ============================================================
export interface DuplicateCandidate {
  profileId: string
  name: string
  similarity: number
  reason: string
}

export interface DuplicateCheckData {
  /** strong | medium | weak | none */
  level: string
  channel: string | null
  candidates: DuplicateCandidate[]
}

export interface MergeResultData {
  mainProfileId: string
  /** ISO 时间，24 小时内可撤销 */
  undoDeadline: string
}

/** 查重检测：传 profileId 即以该档案的 手机/姓名/公司 为依据 */
export function checkDuplicate(payload: { profileId?: string; phone?: string; name?: string; latestCompany?: string }) {
  return request.post<never, { code: number; message: string; data: DuplicateCheckData }>(
    '/talent/duplicate/check',
    payload
  )
}

/** 标记为非重复（不再互相提示） */
export function markNotDuplicate(profileA: string, profileB: string) {
  return request.post<never, { code: number; message: string; data: { ok: boolean } }>(
    '/talent/duplicate/not-duplicate',
    null,
    { params: { profileA, profileB } }
  )
}

/**
 * 合并重复档案。fieldOverrides: { 字段名: 取值来源的 profileId }，
 * 只传与默认（主档案）不一致、需要以被合并档案为准的字段。
 */
export function mergeProfiles(payload: {
  mainProfileId: string
  mergedProfileId: string
  fieldOverrides?: Record<string, string>
}) {
  return request.post<never, { code: number; message: string; data: MergeResultData }>('/talent/merge', payload)
}

/** 撤销合并（24 小时内） */
export function undoMerge(mainProfileId: string) {
  return request.post<never, { code: number; message: string; data: { restored: boolean } }>(
    '/talent/merge/undo',
    { mainProfileId }
  )
}

// ============================================================
// M2 变更历史 + 档案问答（接口契约 2.12 / 2.14）
// ============================================================
export interface TalentChangeItem {
  fieldName: string
  oldValue: string | null
  newValue: string | null
  /** manual | parse | tag_rule | tag_model */
  source: string | null
  changedBy: string | null
  changedByName: string | null
  changedAt: string | null
}

export interface TalentHistoryData {
  list: TalentChangeItem[]
  total: number
  page: number
  pageSize: number
}

export function getTalentHistory(
  id: string,
  params?: { page?: number; pageSize?: number; field?: string }
) {
  return request.get<never, { code: number; message: string; data: TalentHistoryData }>(
    `/talent/${id}/history`,
    { params }
  )
}

export interface TalentQaResult {
  refused: boolean
  /** 拒答原因：not_supported_cross_profile | not_evaluative | not_in_profile */
  reason?: string
  answer: string
  citations: Array<{ section: string; refId: string; snippet: string }>
  confidence: number | null
}

/**
 * 档案问答。契约：档案内未找到时 HTTP 200 + code 60002，
 * 拦截器会 reject —— 调用方需 catch 并视为拒答结果展示。
 */
export function askTalentQa(id: string, question: string) {
  return request.post<never, { code: number; message: string; data: TalentQaResult }>(
    `/talent/${id}/qa`,
    { question }
  )
}

// ============================================================
// M1 候选人 H5 邀请链接（接口契约 2.15）
// ============================================================
export interface InviteCreateData {
  inviteId: string
  /** 明文 token 只在本次响应出现一次，库中仅存 SHA256 */
  inviteToken: string
  inviteUrl: string
  profileId: string
  name: string
  phone: string
  /** fill_profile | upload_resume */
  purpose: string
  /** ISO 时间 */
  expiresAt: string
  validDays: number
}

/**
 * 创建/重发候选人 H5 邀请链接。
 * 重发即作废旧链接：同一档案所有未用/未撤/未过期链接立即失效。
 */
export function createInvite(id: string, purpose: string = 'fill_profile') {
  return request.post<never, { code: number; message: string; data: InviteCreateData }>(
    `/talent/${id}/invite`,
    { purpose }
  )
}
