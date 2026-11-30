import request from './request'
import type {
  KnowledgeBaseConfig,
  KnowledgeBaseDatasetList,
  KnowledgeBaseProvider,
  KnowledgeBaseProviderMeta,
  KnowledgeBaseTestResult,
  ThirdPartyKnowledgeBase,
  ThirdPartyKnowledgeBasePayload
} from '@/types'

export interface KnowledgeBaseConnectionParams {
  provider: KnowledgeBaseProvider
  base_url: string
  /** 留空或传掩码表示沿用已保存密钥 */
  api_key: string
  timeout_s: number
}

export function getKnowledgeBaseConfig() {
  return request.get<KnowledgeBaseConfig>('/knowledge-base/config')
}

export function updateKnowledgeBaseConfig(data: KnowledgeBaseConfig) {
  return request.put<KnowledgeBaseConfig>('/knowledge-base/config', data)
}

export function listKnowledgeBaseProviders() {
  return request.get<KnowledgeBaseProviderMeta[]>('/knowledge-base/providers')
}

export function fetchKnowledgeBaseDatasets(data: KnowledgeBaseConnectionParams) {
  return request.post<KnowledgeBaseDatasetList>('/knowledge-base/datasets', data)
}

/** 用已保存的配置拉取知识库列表（Agent 预设绑定用） */
export function listSavedKnowledgeBaseDatasets() {
  return request.get<KnowledgeBaseDatasetList>('/knowledge-base/datasets')
}

// ---------------------------------------------------------------- 第三方知识库（多连接）
export function listThirdPartyKnowledgeBases() {
  return request.get<ThirdPartyKnowledgeBase[]>('/knowledge-base/third-party')
}

export function createThirdPartyKnowledgeBase(data: ThirdPartyKnowledgeBasePayload) {
  return request.post<ThirdPartyKnowledgeBase>('/knowledge-base/third-party', data)
}

export function updateThirdPartyKnowledgeBase(
  id: string,
  data: ThirdPartyKnowledgeBasePayload
) {
  return request.put<ThirdPartyKnowledgeBase>(`/knowledge-base/third-party/${id}`, data)
}

export function deleteThirdPartyKnowledgeBase(id: string) {
  return request.delete(`/knowledge-base/third-party/${id}`)
}

/** 用户显式点击「查看密钥」时获取明文（列表与详情只返回掩码）。 */
export function revealThirdPartyKnowledgeBaseKey(id: string) {
  return request.get<{ api_key: string }>(`/knowledge-base/third-party/${id}/secret`)
}

export function testKnowledgeBase(
  data: KnowledgeBaseConnectionParams & {
    dataset_id: string
    top_k: number
    score_threshold: number
    question: string
  }
) {
  return request.post<KnowledgeBaseTestResult>('/knowledge-base/test', data)
}
