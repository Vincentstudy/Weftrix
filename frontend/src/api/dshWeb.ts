import request from './request'
import type { DshWebGuiStatus } from '@/types'

/** 官方 DSH Web GUI 状态 */
export function fetchDshWebStatus() {
  return request.get<DshWebGuiStatus>('/dsh-web/status')
}

/** 启动（或重启）官方 DSH Web GUI；dsh web 首次启动较慢，放宽超时 */
export function startDshWeb(payload: { port?: number; restart?: boolean } = {}) {
  return request.post<DshWebGuiStatus>('/dsh-web/start', payload, { timeout: 120000 })
}

/** 停止官方 DSH Web GUI（含子进程树） */
export function stopDshWeb() {
  return request.post<DshWebGuiStatus>('/dsh-web/stop')
}
