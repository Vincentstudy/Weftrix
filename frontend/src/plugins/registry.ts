import { defineAsyncComponent, type Component } from 'vue'

/** 插件贡献的路由声明（后端 /api/plugins/ui-manifest 下发） */
export interface PluginUiRoute {
  path: string
  name?: string
  title?: string
  icon?: string
  /** 本地组件白名单 key，例如 "demo/DemoView" */
  component: string
  pluginKey?: string
}

/** 插件贡献的设置页 Tab 声明 */
export interface PluginUiSettingsTab {
  key: string
  title?: string
  component: string
  pluginKey?: string
}

export interface PluginUiManifest {
  version: number
  routes: PluginUiRoute[]
  settingsTabs?: PluginUiSettingsTab[]
}

type ComponentLoader = () => Promise<Component | { default: Component }>

/**
 * 本地组件白名单：插件只能引用这里登记过的 key。
 * 不接收远程代码或任意路径，避免插件下发可执行脚本带来的供应链风险。
 */
const localComponents: Record<string, ComponentLoader> = {}

export function registerPluginComponent(key: string, loader: ComponentLoader): void {
  localComponents[key] = loader
}

export function hasPluginComponent(key: string): boolean {
  return key in localComponents
}

export function resolvePluginComponent(key: string): Component | null {
  const loader = localComponents[key]
  if (!loader) {
    return null
  }
  return defineAsyncComponent(loader)
}
