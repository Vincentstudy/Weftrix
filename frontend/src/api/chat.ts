import request from './request'
import type { ChatMessage, ChatSession, RunCreateResult } from '@/types'

// ---- 会话 ----

export function listSessions(archived?: boolean) {
  return request.get<ChatSession[]>('/sessions', {
    params: archived === undefined ? undefined : { archived }
  })
}

export function createSession(data: {
  title?: string
  model_config_id?: string | null
  preset_id?: string | null
}) {
  return request.post<ChatSession>('/sessions', data)
}

/** 更新会话绑定（切换模型配置 / Preset / 重命名 / 置顶 / 归档） */
export function updateSession(
  id: string,
  data: {
    title?: string
    model_config_id?: string | null
    preset_id?: string | null
    pinned?: boolean
    archived?: boolean
  }
) {
  return request.patch<ChatSession>(`/sessions/${id}`, data)
}

export function getSession(id: string) {
  return request.get<ChatSession>(`/sessions/${id}`)
}

export function deleteSession(id: string) {
  return request.delete(`/sessions/${id}`)
}

export function listMessages(sessionId: string) {
  return request.get<ChatMessage[]>(`/sessions/${sessionId}/messages`)
}

// ---- 会话归档自动维护 ----

export interface ArchiveConfig {
  enabled: boolean
  inactive_days_threshold: number
  updated_at?: string | null
}

export interface ArchivePreviewItem {
  id: string
  title: string
  user_id: string | null
  archived: boolean
  created_at: string
  archived_at: string | null
  last_message_at: string | null
  inactive_days: number
  will_archive: boolean
}

export interface ArchiveRunResult {
  checked: number
  archived_count: number
  threshold_days: number
  archived_ids: string[]
}

export function getArchiveConfig() {
  return request.get<ArchiveConfig>('/sessions/archive-config')
}

export function saveArchiveConfig(data: { enabled: boolean; inactive_days_threshold: number }) {
  return request.put<ArchiveConfig>('/sessions/archive-config', data)
}

export function previewArchive(threshold?: number) {
  return request.get<ArchivePreviewItem[]>('/sessions/archive-preview', {
    params: threshold === undefined ? undefined : { threshold }
  })
}

export function runArchiveNow(data?: { enabled: boolean; inactive_days_threshold: number }) {
  return request.post<ArchiveRunResult>('/sessions/archive-run', data)
}

// ---- 运行（chat run） ----

/** 查询会话中正在执行的 run（刷新/切页后据此恢复流式展示与计时） */
export function getActiveRun(sessionId: string) {
  return request.get<{ run_id: string | null; started_at: number | null }>(
    `/chat/sessions/${sessionId}/active-run`
  )
}

export interface ActiveRunItem {
  session_id: string
  run_id: string
  started_at: number
}

/** 查询当前用户可见的、正在推理的会话列表（侧边栏状态标记用） */
export function listActiveRuns() {
  return request.get<{ sessions: ActiveRunItem[] }>('/chat/active-runs')
}

/** 发起一次对话运行，multipart/form-data 上传文本、图片与附件 */
export function createRun(
  sessionId: string,
  payload: {
    text: string
    images: File[]
    attachments: File[]
    thinking: boolean
    accessMode?: string
    mode?: 'chat' | 'agent'
    team?: boolean
    /** 本轮联网搜索：开启后后端先检索并注入实时结果 */
    webSearch?: boolean
    /** 模式切换后重跑：复用上一条用户消息，不重复落库 */
    skipUserMessage?: boolean
    /** 已选择继续用 Chat：跳过写任务识别 */
    skipModeGuard?: boolean
  }
) {
  const form = new FormData()
  form.append('text', payload.text)
  form.append('thinking', payload.thinking ? 'true' : 'false')
  form.append('access_mode', payload.accessMode ?? 'workspace')
  form.append('mode', payload.mode ?? 'agent')
  if (payload.team) form.append('team', 'true')
  if (payload.webSearch) form.append('web_search', 'true')
  if (payload.skipUserMessage) form.append('skip_user_message', 'true')
  if (payload.skipModeGuard) form.append('skip_mode_guard', 'true')
  payload.images.forEach((f) => form.append('images', f))
  payload.attachments.forEach((f) => form.append('attachments', f))
  return request.post<RunCreateResult>(`/chat/sessions/${sessionId}/runs`, form)
}

/** 回答智能助手的提问（助手等待输入，如新建文件的文件名） */
export function answerAsk(askId: string, answer: string) {
  return request.post<{ ok: boolean }>(`/chat/asks/${askId}/answer`, { answer })
}

// ---- 代码块运行（仅编程模式会话可用） ----

export interface RunCodeResult {
  language: string
  language_label: string
  command: string
  ok: boolean
  exit_code: number | null
  stdout: string
  stderr: string
  duration_ms: number
  timed_out: boolean
  truncated: boolean
}

/** 在会话工作区内运行一段代码，返回退出码 / 输出 / 耗时 */
export function runCode(
  sessionId: string,
  payload: { language: string; code: string; timeout?: number }
) {
  return request.post<RunCodeResult>(`/chat/sessions/${sessionId}/run-code`, payload)
}

/** 取消运行中的 run（用户点「停止生成」） */
export function cancelRun(sessionId: string, runId: string) {
  return request.post<{ ok: boolean; run_id: string }>(
    `/chat/sessions/${sessionId}/runs/${runId}/cancel`
  )
}

/** 拼接 SSE 流地址（EventSource 无法带请求头，令牌走 ?token= 查询参数） */
export function runStreamUrl(sessionId: string, runId: string) {
  const token = localStorage.getItem('aiops_token')
  const base = `/api/chat/sessions/${sessionId}/runs/${runId}/stream`
  return token ? `${base}?token=${encodeURIComponent(token)}` : base
}
