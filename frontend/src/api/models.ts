import request from './request'
import type { ModelConfig } from '@/types'

// ---- 模型配置 ----

export function listModels() {
  return request.get<ModelConfig[]>('/models')
}

export function createModel(data: Partial<ModelConfig>) {
  return request.post<ModelConfig>('/models', data)
}

export function updateModel(id: string, data: Partial<ModelConfig>) {
  return request.put<ModelConfig>(`/models/${id}`, data)
}

export function deleteModel(id: string) {
  return request.delete(`/models/${id}`)
}

export function activateModel(id: string) {
  return request.post(`/models/${id}/activate`)
}

// ---- 连接测试 ----

export interface ModelTestResult {
  ok: boolean
  latency_ms: number
  detail: string
  models?: string[]
  model_found?: boolean
}

/** 测试已保存的配置 */
export function testModel(id: string) {
  return request.post<ModelTestResult>(`/models/${id}/test`)
}

/** 测试对话框中尚未保存的配置 */
export function testModelDraft(data: Partial<ModelConfig>) {
  return request.post<ModelTestResult>('/models/test', data)
}

// ---- 第三方厂商接入（选择厂商 + 粘贴 API Key） ----

export interface ProviderOption {
  provider: string
  label: string
  base_url: string
  models: string[]
}

/** 可下拉选择的 OpenAI 兼容厂商（含各厂商常用模型） */
export function listProviders() {
  return request.get<ProviderOption[]>('/models/providers')
}

/** 一键接入识别出的厂商与模型 */
export function connectProvider(payload: {
  api_key: string
  provider: string
  model: string
  name?: string
}) {
  return request.post<ModelConfig>('/models/providers/connect', payload)
}
