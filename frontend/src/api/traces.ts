import request from './request'
import type { RunSummary, RunTrajectory, TraceEvent } from '@/types'

// ---- 运行轨迹 ----

export function listTraces(sessionId: string) {
  return request.get<TraceEvent[]>(`/traces/sessions/${sessionId}`)
}

/** 会话下的运行列表（按开始时间倒序，含时长/轮数/工具调用统计） */
export function listSessionRuns(sessionId: string) {
  return request.get<RunSummary[]>(`/traces/sessions/${sessionId}/runs`)
}

/** 单次运行的聚合轨迹：轮次 + 步骤 + 统计 */
export function getRunTrajectory(runId: string) {
  return request.get<RunTrajectory>(`/traces/runs/${runId}/trajectory`)
}
