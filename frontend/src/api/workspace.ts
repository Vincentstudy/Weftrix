import request from './request'
import type {
  SessionWorkspace,
  WorkspaceDirs,
  WorkspaceFile,
  WorkspaceListing,
  WorkspaceSummary
} from '@/types'

/** 浏览平台工作区下的目录（path 相对工作区根目录） */
export function browseWorkspaceDirs(path = '') {
  return request.get<WorkspaceDirs>('/workspace/dirs', { params: { path } })
}

/** 查询会话当前绑定的工作区 */
export function getSessionWorkspace(sessionId: string) {
  return request.get<SessionWorkspace>(`/workspace/sessions/${sessionId}/workspace`)
}

/** 绑定会话工作区；path 为空表示恢复默认 */
export function bindSessionWorkspace(sessionId: string, path: string | null) {
  return request.post<SessionWorkspace>(`/workspace/sessions/${sessionId}/workspace`, {
    path
  })
}

/** 会话工作区概要（文件数 / 总大小 / 根目录） */
export function getWorkspaceSummary(sessionId: string) {
  return request.get<WorkspaceSummary>(`/workspace/sessions/${sessionId}/summary`)
}

/** 列出工作区目录（path 为空表示根目录） */
export function listWorkspaceFiles(sessionId: string, path = '') {
  return request.get<WorkspaceListing>(`/workspace/sessions/${sessionId}/files`, {
    params: { path }
  })
}

/** 读取工作区文件内容 */
export function readWorkspaceFile(sessionId: string, path: string) {
  return request.get<WorkspaceFile>(`/workspace/sessions/${sessionId}/file`, { params: { path } })
}

/** 删除工作区文件 / 目录 */
export function deleteWorkspaceEntry(sessionId: string, path: string) {
  return request.delete<{ ok: boolean; path: string; is_dir: boolean }>(
    `/workspace/sessions/${sessionId}/file`,
    { params: { path } }
  )
}

/** 下载工作区文件（走认证请求头，再用 blob 触发浏览器下载） */
export async function downloadWorkspaceFile(sessionId: string, path: string) {
  const res = await request.get(`/workspace/sessions/${sessionId}/download`, {
    params: { path },
    responseType: 'blob'
  })
  const url = URL.createObjectURL(res.data as Blob)
  const link = document.createElement('a')
  link.href = url
  link.download = path.split('/').pop() || 'download'
  link.click()
  URL.revokeObjectURL(url)
}

/** 拉取工作区文件二进制（PDF 内嵌预览用，需携带认证头，不能直接用 iframe 地址） */
export async function fetchWorkspaceFileBlob(sessionId: string, path: string): Promise<Blob> {
  const res = await request.get(`/workspace/sessions/${sessionId}/download`, {
    params: { path },
    responseType: 'blob'
  })
  const data = res.data as Blob
  return data.type === 'application/pdf' ? data : new Blob([data], { type: 'application/pdf' })
}

/** Excel 预览中的单个 sheet */
export interface PreviewSheet {
  name: string
  rows: string[][]
  total_rows: number
  total_cols: number
  truncated: boolean
}

/** PPT 预览中的单页幻灯片 */
export interface PreviewSlideLine {
  level: number
  text: string
}

export interface PreviewSlide {
  index: number
  title: string
  lines: PreviewSlideLine[]
}

/** 工作区文件在线预览数据：Word 为 HTML，Excel 为表数据，PPT 为幻灯片结构，文本为原文 */
export type WorkspacePreview =
  | { kind: 'word'; name: string; size: number; html: string; truncated: boolean }
  | { kind: 'excel'; name: string; size: number; sheets: PreviewSheet[]; truncated: boolean }
  | {
      kind: 'ppt'
      name: string
      size: number
      slides: PreviewSlide[]
      total: number
      truncated: boolean
    }
  | { kind: 'text'; name: string; size: number; text: string; truncated: boolean }
  | { kind: 'pdf'; name: string; size: number; url?: string; truncated?: boolean }
  | { kind: 'unsupported'; name: string; size: number; message: string; truncated?: boolean }

/** 获取工作区文件在线预览数据 */
export function previewWorkspaceFile(sessionId: string, path: string) {
  return request.get<WorkspacePreview>(`/workspace/sessions/${sessionId}/preview`, {
    params: { path }
  })
}

/**
 * 获取用户上传附件的在线预览数据。
 * path 为消息块里记录的附件相对路径：<session_id>/<存储文件名>
 */
export function previewAttachment(sessionId: string, path: string) {
  return request.get<WorkspacePreview>(`/sessions/${sessionId}/attachment-preview`, {
    params: { path }
  })
}

/** 附件的静态直链（/api/files 受 files.read 权限保护，需携带登录令牌） */
export function attachmentUrl(path: string) {
  const url = `/api/files/${path.split('/').map(encodeURIComponent).join('/')}`
  const token = localStorage.getItem('aiops_token')
  return token ? `${url}?token=${encodeURIComponent(token)}` : url
}

/** 下载用户上传的附件 */
export function downloadAttachment(path: string, filename?: string) {
  const link = document.createElement('a')
  link.href = attachmentUrl(path)
  link.download = filename || path.split('/').pop() || 'download'
  link.click()
}
