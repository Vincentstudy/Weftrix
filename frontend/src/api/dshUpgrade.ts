import request from './request'
import type { DshUpgradeLog, DshUpgradeStatus } from '@/types'

/** 升级面板状态（使用后端缓存的最新版本） */
export function fetchDshUpgradeStatus() {
  return request.get<DshUpgradeStatus>('/dsh-upgrade/status')
}

/** 强制检查 npm / PyPI 最新版本 */
export function checkDshUpgrade() {
  return request.post<DshUpgradeStatus>('/dsh-upgrade/check', undefined, { timeout: 60000 })
}

/** 一键升级（后台执行，前端轮询状态与日志）；force 忽略插件兼容性风险 */
export function startDshUpgrade(components?: string[], force = false) {
  return request.post<DshUpgradeStatus>(
    '/dsh-upgrade/start',
    { components, force },
    { timeout: 60000 }
  )
}

/** 一键回滚到最近一次升级前的版本；force 忽略插件兼容性风险 */
export function rollbackDshUpgrade(components?: string[], force = false) {
  return request.post<DshUpgradeStatus>(
    '/dsh-upgrade/rollback',
    { components, force },
    { timeout: 60000 }
  )
}

/** 增量读取升级日志，offset 为已读取行数 */
export function fetchDshUpgradeLog(offset: number) {
  return request.get<DshUpgradeLog>('/dsh-upgrade/log', { params: { offset } })
}
