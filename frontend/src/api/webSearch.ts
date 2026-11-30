import request from './request'

/** 联网搜索引擎（与后端 PROVIDERS 对齐） */
export interface WebSearchProviderMeta {
  provider: string
  label: string
  free: boolean
  requires_api_key: boolean
  requires_base_url: boolean
  api_url: string
  description: string
}

export interface WebSearchConfig {
  enabled: boolean
  provider: string
  /** 已保存的密钥掩码（如 abcd****wxyz），保存时原样回传表示沿用 */
  api_key: string
  has_api_key: boolean
  provider_label: string
  configured: boolean
  base_url: string
  proxy_url: string
  max_results: number
  include_date: boolean
  timeout_s: number
  blacklist: string[]
  updated_at?: string | null
}

export type WebSearchConfigInput = Omit<
  WebSearchConfig,
  'has_api_key' | 'provider_label' | 'configured' | 'updated_at'
>

export interface WebSearchResult {
  title: string
  url: string
  snippet: string
  source: string
  published_at?: string
}

export interface WebSearchTestResult {
  ok: boolean
  provider: string
  provider_label: string
  query: string
  latency_ms: number
  total: number
  results: WebSearchResult[]
  warning: string
}

export interface WebSearchStatus {
  enabled: boolean
  /** 是否具备开启条件（内置搜索可用或平台搜索引擎已配置） */
  available: boolean
  /** 联网搜索插件当前是否启用 */
  plugin_enabled: boolean
  /** 当前用户是否有插件管理权限 */
  can_control: boolean
  provider: string
  provider_label: string
  configured: boolean
  max_results: number
}

export function getWebSearchConfig() {
  return request.get<WebSearchConfig>('/web-search/config')
}

export function updateWebSearchConfig(data: WebSearchConfigInput) {
  return request.put<WebSearchConfig>('/web-search/config', data)
}

export function listWebSearchProviders() {
  return request.get<WebSearchProviderMeta[]>('/web-search/providers')
}

export function testWebSearch(data: {
  provider: string
  api_key: string
  base_url: string
  proxy_url: string
  timeout_s: number
  max_results: number
  query: string
}) {
  return request.post<WebSearchTestResult>('/web-search/test', data)
}

/** 聊天输入框开关的可用状态（仅需 chat.run 权限） */
export function getWebSearchStatus() {
  return request.get<WebSearchStatus>('/chat/web-search/status')
}

/** 对话开关 → 同步启停「联网搜索」插件（需插件管理权限） */
export function setWebSearchState(enabled: boolean) {
  return request.put<WebSearchStatus>('/chat/web-search/state', { enabled })
}
