import type { Router, RouteRecordRaw } from 'vue-router'
import request from '@/api/request'
import { resolvePluginComponent, type PluginUiManifest, type PluginUiRoute } from './registry'

/** 已由插件动态注入的路由名，便于停用插件时精确移除 */
const addedRouteNames = new Set<string>()

/** 拉取当前用户可用插件的 UI 清单（失败时静默，保持现有静态路由） */
export async function fetchPluginUiManifest(presetId?: string): Promise<PluginUiManifest> {
  const res = await request.get<PluginUiManifest>('/plugins/ui-manifest', {
    params: presetId ? { preset_id: presetId } : undefined,
    silent: true
  })
  return res.data
}

function toRouteRecord(route: PluginUiRoute): RouteRecordRaw | null {
  const component = resolvePluginComponent(route.component)
  if (!component) {
    console.warn(`[plugins] 组件未在白名单中，已跳过: ${route.component}`)
    return null
  }
  const name =
    route.name || `plugin-${route.component.replace(/[^A-Za-z0-9_-]/g, '-').toLowerCase()}`
  return {
    path: route.path,
    name,
    component,
    meta: {
      title: route.title || route.name || route.path,
      icon: route.icon,
      pluginKey: route.pluginKey,
      pluginContributed: true
    }
  }
}

/** 按清单注入插件路由，返回本次新增的路由名 */
export function applyPluginRoutes(router: Router, manifest: PluginUiManifest): string[] {
  const applied: string[] = []
  for (const route of manifest.routes || []) {
    const record = toRouteRecord(route)
    if (!record || typeof record.name !== 'string') {
      continue
    }
    if (addedRouteNames.has(record.name)) {
      continue
    }
    router.addRoute(record)
    addedRouteNames.add(record.name)
    applied.push(record.name)
  }
  return applied
}

/** 移除所有由插件注入的路由（停用插件后无需刷新页面） */
export function removePluginRoutes(router: Router): void {
  for (const name of addedRouteNames) {
    if (router.hasRoute(name)) {
      router.removeRoute(name)
    }
  }
  addedRouteNames.clear()
}

/** 登录后调用：先清理旧插件路由，再按最新清单重新注入 */
export async function syncPluginRoutes(router: Router, presetId?: string): Promise<string[]> {
  try {
    const manifest = await fetchPluginUiManifest(presetId)
    removePluginRoutes(router)
    return applyPluginRoutes(router, manifest)
  } catch (error) {
    console.warn('[plugins] 拉取 UI 清单失败，保持现有静态路由', error)
    return []
  }
}
