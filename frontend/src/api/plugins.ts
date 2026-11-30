import request from './request'
import type {
  MarketInstallResult,
  MarketPlugin,
  PlatformSyncResult,
  Plugin,
  PluginMarketResult,
  PluginTestResult
} from '@/types'

/** 插件列表 */
export function listPlugins() {
  return request.get<Plugin[]>('/plugins')
}

/** 自研插件：表单创建 */
export function createPlugin(data: Partial<Plugin>) {
  return request.post<Plugin>('/plugins', data)
}

/** 第三方插件：上传 .json 清单或 .zip 安装包 */
export function installPlugin(file: File) {
  const form = new FormData()
  form.append('file', file)
  return request.post<Plugin>('/plugins/install', form, {
    headers: { 'Content-Type': 'multipart/form-data' }
  })
}

export function updatePlugin(id: string, data: Partial<Plugin>) {
  return request.put<Plugin>(`/plugins/${id}`, data)
}

export function togglePlugin(id: string) {
  return request.post<Plugin>(`/plugins/${id}/toggle`)
}

export function deletePlugin(id: string) {
  return request.delete(`/plugins/${id}`)
}

/** 插件自测：不传 tool 时返回注入内容预览，传 tool 时真实执行一次 */
export function testPlugin(id: string, payload: { tool?: string; arguments?: Record<string, any> } = {}) {
  return request.post<PluginTestResult>(`/plugins/${id}/test`, payload)
}

/** 内置示例清单（一键填充 / 格式参考） */
export function listPluginSamples() {
  return request.get<Partial<Plugin>[]>('/plugins/samples')
}

/** 插件市场：分页列出 dsh-market 社区目录中的插件 */
export function fetchPluginMarket(params: {
  page?: number
  page_size?: number
  q?: string
  category?: string
  refresh?: boolean
}) {
  return request.get<PluginMarketResult>('/plugins/market', { params })
}

/** 安装市场插件：后端调用 dsh CLI 写入 web profile（含 GUI 自动重启时间） */
export function installMarketPlugin(name: string, options: { allowIncompatible?: boolean } = {}) {
  // 安装走 pnpm，首次下载依赖可能较慢；兼容模式还要批量授予版本豁免，超时再放宽
  return request.post<MarketInstallResult>(
    '/plugins/market/install',
    { name, allow_incompatible: options.allowIncompatible ?? false },
    { timeout: 420000 }
  )
}

/** 已安装的市场插件（读取 dsh web profile 依赖） */
export function fetchInstalledMarketPlugins() {
  return request.get<{ total: number; items: MarketPlugin[] }>('/plugins/market/installed')
}

/** 卸载市场插件：后端调用 dsh CLI 从 web profile 移除（含 GUI 自动重启时间） */
export function uninstallMarketPlugin(name: string) {
  return request.post<MarketInstallResult>('/plugins/market/uninstall', { name }, { timeout: 300000 })
}

/** 手动同步平台聊天 profile（weftrix）：聊天型市场插件补进、残留移除（幂等） */
export function syncPlatformProfile() {
  return request.post<PlatformSyncResult>('/plugins/market/sync-platform', {}, { timeout: 300000 })
}
