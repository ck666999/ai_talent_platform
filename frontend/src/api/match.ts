/**
 * M6 岗位与匹配 API - 接口契约 3.1-3.7
 */
import request from '@/api/index'

export interface Position {
  id: string
  name: string
  deptId: string | null
  deptName: string | null
  level: string | null
  category: string
  status: string
  matchedCount: number
  version: number
  weightVersion: string
  publishedAt: string | null
  updatedAt: string | null
}

export interface MatchListItem {
  matchId: string
  profileId: string
  name: string
  city: string | null
  latestCompany: string | null
  highestEdu: string | null
  workYears: number | null
  gradeBand: 'high' | 'medium' | 'normal' | 'low'
  shortfallCount: number
  dataAsOf: string | null
  /** 候选人期望岗位（B 方案：让"这个人想应聘什么"可见） */
  expectPosition: string | null
  /** 期望岗位是否与当前岗位对应（归一化/包含/核心词判定） */
  expectMatches: boolean
}

export interface MatchDimension {
  dimCode: string
  dimName: string
  actual: number
  expect: number
  minScore: number | null
  weight: number
  contribution: number
  dataAsOf: string | null
  dataAgeDays: number | null
}

export interface MatchDetail {
  matchId: string
  profileId: string
  positionId: string
  positionName: string
  totalScore: number
  gradeBand: string
  hardGates: Array<{
    item: string
    required: string | null
    actual: string | null
    passed: boolean
    note?: string | null
  }>
  dimensions: MatchDimension[]
  skillBonus: number
  shortfalls: Array<{ dimCode: string; dimName: string; delta: number; level: string }>
  weightVersion: string
  formula: string
}

export interface PositionListData {
  list: Position[]
  total: number
  page: number
  pageSize: number
}

export function listPositions(params?: {
  page?: number
  pageSize?: number
  status?: string
  deptId?: string
  category?: string
  keyword?: string
}) {
  return request.get<never, { code: number; message: string; data: PositionListData }>(
    '/positions',
    { params }
  )
}

/** 发布岗位（契约 3.4 POST /positions/{id}/publish）；权限 position:publish（HR 负责人/系统管理员） */
export interface PositionPublishResult {
  status: string
  publishedAt: string
}

export function publishPosition(id: string) {
  return request.post<never, { code: number; message: string; data: PositionPublishResult }>(
    `/positions/${id}/publish`
  )
}

/** ---------- 新建岗位（契约 3.2 POST /positions） ---------- */
export interface PositionRequirementInput {
  dimCode: string
  minScore?: number | null
  expectScore: number
  weight: number
}
export interface PositionHardGatesInput {
  edu?: string | null
  workYears?: number | null
  major?: string | null
  certs: string[]
  certsHardEnabled: boolean
}
export interface PositionSkillPrefsInput {
  skills: string[]
  city?: string | null
}
export interface PositionCreatePayload {
  name: string
  deptId?: string | null
  level?: string | null
  category: string
  jdText?: string | null
  hardGates?: PositionHardGatesInput | null
  requirements: PositionRequirementInput[]
  skillPrefs?: PositionSkillPrefsInput | null
}
export interface PositionCreateResult {
  id: string
  status: string
}

/** 创建后为草稿，需 HR 发布；权限 position:write */
export function createPosition(payload: PositionCreatePayload) {
  return request.post<never, { code: number; message: string; data: PositionCreateResult }>(
    '/positions',
    payload
  )
}

export function computeMatch(positionId: string) {
  return request.post<never, { code: number; message: string; data: any }>('/match/compute', { positionId })
}

export function listMatches(
  positionId: string,
  params?: {
    page?: number
    pageSize?: number
    gradeBand?: string
    sortBy?: string
    /** 仅看期望岗位与当前岗位对应的候选人 */
    onlyApplicants?: boolean
  }
) {
  return request.get<
    never,
    {
      code: number
      message: string
      data: {
        list: MatchListItem[]
        total: number
        page: number
        pageSize: number
        excludedCount: number
        applicantCount: number
        onlyApplicants: boolean
      }
    }
  >(`/match/${positionId}/list`, { params })
}

export function getMatchDetail(matchId: string) {
  return request.get<never, { code: number; message: string; data: MatchDetail }>(
    `/match/${matchId}/detail`
  )
}

/** 缺口（self/team/org） */
export function getGaps(params: { view: 'self' | 'team' | 'org'; profileId?: string; deptId?: string; positionId?: string }) {
  return request.get<never, { code: number; message: string; data: Record<string, any> }>('/gaps', {
    params,
  })
}

/** 培训记录 */
export function listTraining(params?: { page?: number; pageSize?: number; profileId?: string }) {
  return request.get<never, { code: number; message: string; data: any }>('/training/records', { params })
}

export function confirmTraining(recordId: string, status: 'active' | 'revoked') {
  return request.post<never, { code: number; message: string; data: any }>(
    `/training/records/${recordId}/confirm`,
    { status }
  )
}
