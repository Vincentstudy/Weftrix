import request from './request'
import type { UsageStats } from '@/types'

/** 获取 token 用量统计；tz_offset 让后端按浏览器本地时区切分「今日」 */
export function getUsageStats(days = 14) {
  return request.get<UsageStats>('/usage/stats', {
    params: { days, tz_offset: new Date().getTimezoneOffset() }
  })
}
