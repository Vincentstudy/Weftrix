import request from './request'
import type { ScheduledTask, ScheduledTaskInput, ScheduledTaskRunResult } from '@/types'

// ---- 定时任务 ----

export function listScheduledTasks() {
  return request.get<ScheduledTask[]>('/scheduled-tasks')
}

export function createScheduledTask(data: ScheduledTaskInput) {
  return request.post<ScheduledTask>('/scheduled-tasks', data)
}

export function updateScheduledTask(id: string, data: ScheduledTaskInput) {
  return request.put<ScheduledTask>(`/scheduled-tasks/${id}`, data)
}

export function deleteScheduledTask(id: string) {
  return request.delete(`/scheduled-tasks/${id}`)
}

/** 暂停 / 恢复任务（恢复时按当前时间重新计算下次执行） */
export function toggleScheduledTask(id: string) {
  return request.post<ScheduledTask>(`/scheduled-tasks/${id}/toggle`)
}

/** 立即执行一次定时任务 */
export function runScheduledTask(id: string) {
  return request.post<ScheduledTaskRunResult>(`/scheduled-tasks/${id}/run`, undefined, {
    timeout: 300000
  })
}
