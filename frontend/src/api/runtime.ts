import request from './request'
import type { RuntimeSettingInfo } from '@/types'

/** 当前运行时模式与 SDK 可用性 */
export function fetchRuntimeSetting() {
  return request.get<RuntimeSettingInfo>('/runtime/settings')
}

/** 切换运行时（sdk / local），下一轮对话生效 */
export function saveRuntimeSetting(mode: string) {
  return request.put<RuntimeSettingInfo>('/runtime/settings', { mode })
}
