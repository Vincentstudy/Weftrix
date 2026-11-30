import request from './request'
import type { WorkspacePreview } from './workspace'
import type {
  OwnKnowledgeBase,
  OwnKnowledgeBasePayload,
  OwnKnowledgeChunk,
  OwnKnowledgeDocument,
  OwnKnowledgeEmbeddingModel,
  OwnKnowledgeMeta,
  OwnKnowledgeQaPair,
  OwnKnowledgeQaPayload,
  OwnKnowledgeSearchResult,
  OwnKnowledgeWebpagePayload
} from '@/types'

/** 支持的文档格式、知识库类型、嵌入模型与向量库状态 */
export function getOwnKnowledgeMeta() {
  return request.get<OwnKnowledgeMeta>('/kb/meta')
}

/** 可选的嵌入模型（模型名含 embedding / bge / gte 等） */
export function listOwnKnowledgeEmbeddingModels() {
  return request.get<OwnKnowledgeEmbeddingModel[]>('/kb/embedding-models')
}

export function listOwnKnowledgeBases() {
  return request.get<{ knowledge_bases: OwnKnowledgeBase[]; total: number }>('/kb')
}

export function createOwnKnowledgeBase(data: OwnKnowledgeBasePayload) {
  return request.post<OwnKnowledgeBase>('/kb', data)
}

export function updateOwnKnowledgeBase(id: string, data: OwnKnowledgeBasePayload) {
  return request.put<OwnKnowledgeBase>(`/kb/${id}`, data)
}

export function deleteOwnKnowledgeBase(id: string) {
  return request.delete<{ ok: boolean }>(`/kb/${id}`)
}

export function listOwnKnowledgeDocuments(kbId: string) {
  return request.get<{ documents: OwnKnowledgeDocument[]; total: number }>(
    `/kb/${kbId}/documents`
  )
}

/** 上传文档时可选的分块设置与解析引擎（留空沿用知识库默认值） */
export interface OwnKnowledgeUploadOptions {
  title?: string
  chunkSize?: number
  chunkOverlap?: number
  chunkStrategy?: string
  separators?: string[]
  parserEngine?: string
}

/** 上传文档并立即切片入库 */
export function uploadOwnKnowledgeDocument(
  kbId: string,
  file: File,
  options: OwnKnowledgeUploadOptions = {}
) {
  const form = new FormData()
  form.append('file', file)
  if (options.title) form.append('title', options.title)
  if (options.chunkSize !== undefined) form.append('chunk_size', String(options.chunkSize))
  if (options.chunkOverlap !== undefined) {
    form.append('chunk_overlap', String(options.chunkOverlap))
  }
  if (options.chunkStrategy) form.append('chunk_strategy', options.chunkStrategy)
  if (options.separators?.length) form.append('separators', JSON.stringify(options.separators))
  if (options.parserEngine) form.append('parser_engine', options.parserEngine)
  return request.post<OwnKnowledgeDocument>(`/kb/${kbId}/documents`, form, {
    headers: { 'Content-Type': 'multipart/form-data' }
  })
}

export function deleteOwnKnowledgeDocument(docId: string) {
  return request.delete<{ ok: boolean }>(`/kb/documents/${docId}`)
}

/** 重建知识请求参数：留空沿用知识库默认值 */
export interface OwnKnowledgeReparsePayload {
  chunkSize?: number
  chunkOverlap?: number
  chunkStrategy?: string
  separators?: string[]
  parserEngine?: string
}

/** 重建知识：清空旧切片，按新配置重新解析原文并重建向量索引 */
export function reparseOwnKnowledgeDocument(docId: string, data: OwnKnowledgeReparsePayload = {}) {
  return request.post<OwnKnowledgeDocument>(`/kb/documents/${docId}/reparse`, {
    chunk_size: data.chunkSize,
    chunk_overlap: data.chunkOverlap,
    chunk_strategy: data.chunkStrategy || '',
    separators: data.separators || [],
    parser_engine: data.parserEngine || ''
  })
}

/** 导入网页：抓取正文并按分块设置切片入库 */
export function importOwnKnowledgeWebpage(kbId: string, data: OwnKnowledgeWebpagePayload) {
  return request.post<OwnKnowledgeDocument>(`/kb/${kbId}/webpages`, {
    url: data.url,
    title: data.title || '',
    chunk_size: data.chunkSize,
    chunk_overlap: data.chunkOverlap,
    chunk_strategy: data.chunkStrategy || '',
    separators: data.separators || []
  })
}

export function listOwnKnowledgeChunks(docId: string, limit = 20) {
  return request.get<{ doc_id: string; chunks: OwnKnowledgeChunk[]; total: number }>(
    `/kb/documents/${docId}/chunks`,
    { params: { limit } }
  )
}

/** 检索自有知识库：kbIds 为空表示全部启用的知识库 */
export function searchOwnKnowledge(question: string, kbIds: string[] = [], topK = 5) {
  return request.post<OwnKnowledgeSearchResult>('/kb/search', {
    question,
    kb_ids: kbIds,
    top_k: topK
  })
}

// ---------------------------------------------------------------- 文档原格式预览
// 复用工作区预览的返回结构（kind: word/excel/ppt/pdf/text/unsupported）
export function previewKbDocument(docId: string) {
  // 静默：原文缺失/格式不支持时由调用方降级为片段预览，不弹全局错误
  return request.get<WorkspacePreview>(`/kb/documents/${docId}/preview`, { silent: true })
}

/** 拉取知识库文档原文二进制（PDF 内嵌预览 / 下载用，需认证头） */
export async function fetchKbDocumentBlob(docId: string): Promise<Blob> {
  const res = await request.get(`/kb/documents/${docId}/file`, { responseType: 'blob' })
  return res.data as Blob
}

/** 下载知识库文档原文（blob 触发浏览器保存） */
export async function downloadKbDocument(docId: string, filename: string) {
  const blob = await fetchKbDocumentBlob(docId)
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename || 'download'
  link.click()
  URL.revokeObjectURL(url)
}

/** 按知识库名 + 文档名反查 doc_id（兼容 kb_sources 未带 doc_id 的历史消息） */
export function resolveKbDocument(dataset: string, filename: string) {
  // 静默：第三方知识库与历史消息在本地无记录，反查失败应退回片段预览
  return request.get<{ doc_id: string; kb_id: string }>('/kb/preview/resolve', {
    params: { dataset, filename },
    silent: true
  })
}

// ---------------------------------------------------------------- 问答类型知识库
export function listOwnKnowledgeQaPairs(kbId: string) {
  return request.get<{ qa_pairs: OwnKnowledgeQaPair[]; total: number }>(
    `/kb/${kbId}/qa-pairs`
  )
}

export function createOwnKnowledgeQaPair(kbId: string, data: OwnKnowledgeQaPayload) {
  return request.post<OwnKnowledgeQaPair>(`/kb/${kbId}/qa-pairs`, data)
}

export function updateOwnKnowledgeQaPair(pairId: string, data: OwnKnowledgeQaPayload) {
  return request.put<OwnKnowledgeQaPair>(`/kb/qa-pairs/${pairId}`, data)
}

export function deleteOwnKnowledgeQaPair(pairId: string) {
  return request.delete<{ ok: boolean }>(`/kb/qa-pairs/${pairId}`)
}
