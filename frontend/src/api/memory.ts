import request from './request'

/** 记忆功能全局配置（默认关闭） */
export interface MemoryConfig {
  enabled: boolean
  auto_capture: boolean
  inject_limit: number
  updated_at?: string | null
}

export interface MemoryItem {
  id: string
  content: string
  category: 'preference' | 'fact' | 'instruction'
  source: 'manual' | 'auto'
  session_id?: string | null
  hits: number
  created_at: string
}

export type MemoryCategory = MemoryItem['category']

export function getMemoryConfig() {
  return request.get<MemoryConfig>('/memory/config')
}

export function updateMemoryConfig(data: Partial<MemoryConfig>) {
  return request.put<MemoryConfig>('/memory/config', data)
}

export function listMemoryItems() {
  return request.get<MemoryItem[]>('/memory/items')
}

export function createMemoryItem(content: string, category: MemoryCategory = 'fact') {
  return request.post<MemoryItem>('/memory/items', { content, category })
}

export function deleteMemoryItem(id: string) {
  return request.delete<{ ok: boolean }>(`/memory/items/${id}`)
}

export function clearMemoryItems() {
  return request.delete<{ deleted: number }>('/memory/items')
}
