import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

export type ThemeMode = 'light' | 'dark'

export interface AppTab {
  path: string
  title: string
}

const MODE_KEY = 'aiops-theme-mode'
const COLOR_KEY = 'aiops-theme-color'
const COLLAPSE_KEY = 'aiops-sidebar-collapsed'

/** Teek 风格可选主题色 */
export const THEME_COLORS = [
  { name: '拂晓蓝', value: '#5D87FF' },
  { name: '极客蓝', value: '#409EFF' },
  { name: '酱紫', value: '#7C5CFC' },
  { name: '极光绿', value: '#00B96B' },
  { name: '日暮橙', value: '#FF7D00' },
  { name: '薄暮红', value: '#F5222D' },
  { name: '明青', value: '#13C2C2' }
]

function hexToRgb(hex: string): [number, number, number] {
  const value = hex.replace('#', '')
  const full = value.length === 3 ? value.split('').map((c) => c + c).join('') : value
  const num = Number.parseInt(full, 16)
  return [(num >> 16) & 255, (num >> 8) & 255, num & 255]
}

/** 将颜色与目标色混合，用于生成 Element Plus 主题色阶 */
function mix(hex: string, target: string, weight: number): string {
  const [r1, g1, b1] = hexToRgb(hex)
  const [r2, g2, b2] = hexToRgb(target)
  const to = (a: number, b: number) => Math.round(a * (1 - weight) + b * weight)
  return `#${[to(r1, r2), to(g1, g2), to(b1, b2)]
    .map((n) => n.toString(16).padStart(2, '0'))
    .join('')}`
}

function rgba(hex: string, alpha: number): string {
  const [r, g, b] = hexToRgb(hex)
  return `rgb(${r} ${g} ${b} / ${alpha})`
}

export const useAppStore = defineStore('app', () => {
  const themeMode = ref<ThemeMode>((localStorage.getItem(MODE_KEY) as ThemeMode) || 'light')
  const primaryColor = ref(localStorage.getItem(COLOR_KEY) || THEME_COLORS[0].value)
  const collapsed = ref(localStorage.getItem(COLLAPSE_KEY) === '1')
  const tabs = ref<AppTab[]>([])

  const isDark = computed(() => themeMode.value === 'dark')

  /** 把主题色与明暗模式写入 document，Element Plus 与自定义变量同时生效 */
  function applyTheme() {
    const root = document.documentElement
    const dark = themeMode.value === 'dark'
    root.classList.toggle('dark', dark)

    const base = primaryColor.value
    // 暗色下浅色阶向暗背景混合，避免出现刺眼的浅色块
    const blendTarget = dark ? '#141416' : '#ffffff'
    root.style.setProperty('--el-color-primary', base)
    root.style.setProperty('--el-color-primary-light-3', mix(base, blendTarget, 0.3))
    root.style.setProperty('--el-color-primary-light-5', mix(base, blendTarget, 0.5))
    root.style.setProperty('--el-color-primary-light-7', mix(base, blendTarget, 0.7))
    root.style.setProperty('--el-color-primary-light-8', mix(base, blendTarget, 0.8))
    root.style.setProperty('--el-color-primary-light-9', mix(base, blendTarget, 0.9))
    root.style.setProperty('--el-color-primary-dark-2', mix(base, '#000000', 0.2))

    root.style.setProperty('--app-primary', base)
    root.style.setProperty('--app-primary-soft', rgba(base, dark ? 0.18 : 0.1))
    root.style.setProperty('--app-primary-softer', rgba(base, dark ? 0.12 : 0.06))
    root.style.setProperty('--app-primary-shadow', rgba(base, dark ? 0.3 : 0.22))
  }

  function setMode(mode: ThemeMode) {
    themeMode.value = mode
    localStorage.setItem(MODE_KEY, mode)
    applyTheme()
  }

  function toggleMode() {
    setMode(themeMode.value === 'dark' ? 'light' : 'dark')
  }

  function setPrimaryColor(color: string) {
    primaryColor.value = color
    localStorage.setItem(COLOR_KEY, color)
    applyTheme()
  }

  function toggleSidebar() {
    collapsed.value = !collapsed.value
    localStorage.setItem(COLLAPSE_KEY, collapsed.value ? '1' : '0')
  }

  function addTab(tab: AppTab) {
    if (!tab.path || !tab.title) return
    const exist = tabs.value.find((t) => t.path === tab.path)
    if (exist) {
      if (exist.title !== tab.title) exist.title = tab.title
      return
    }
    tabs.value.push({ ...tab })
  }

  function removeTab(path: string): string | null {
    const index = tabs.value.findIndex((t) => t.path === path)
    if (index === -1) return null
    tabs.value.splice(index, 1)
    return tabs.value[index - 1]?.path ?? tabs.value[index]?.path ?? null
  }

  function closeOtherTabs(path: string) {
    tabs.value = tabs.value.filter((t) => t.path === path)
  }

  function init() {
    applyTheme()
  }

  return {
    themeMode,
    primaryColor,
    collapsed,
    tabs,
    isDark,
    applyTheme,
    setMode,
    toggleMode,
    setPrimaryColor,
    toggleSidebar,
    addTab,
    removeTab,
    closeOtherTabs,
    init
  }
})
