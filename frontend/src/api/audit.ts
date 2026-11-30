import request from './request'

export interface AuditLogItem {
  id: string
  username: string
  module: string
  action: string
  method: string
  path: string
  query: string
  status_code: number
  duration_ms: number
  ip: string
  user_agent: string
  created_at: string
}

export interface AuditOverview {
  total_today: number
  users_today: number
  errors_today: number
  total_all: number
  modules: { name: string; count: number }[]
  users: { name: string; count: number }[]
  generated_at: string
}

export interface AuditLogQuery {
  username?: string
  module?: string
  method?: string
  result?: string
  keyword?: string
  start?: string
  end?: string
  page?: number
  page_size?: number
}

export interface AuditLogPage {
  total: number
  page: number
  page_size: number
  items: AuditLogItem[]
}

/** 审计总览：今日概览与模块 / 用户分布 */
export function fetchAuditOverview() {
  return request.get<AuditOverview>('/audit/overview')
}

/** 分页查询审计记录 */
export function fetchAuditLogs(params: AuditLogQuery) {
  return request.get<AuditLogPage>('/audit/logs', { params })
}
