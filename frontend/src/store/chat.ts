import { ref } from 'vue'
import { defineStore } from 'pinia'
import { createSession, deleteSession, listActiveRuns, listSessions, updateSession } from '@/api/chat'
import type { ChatSession } from '@/types'

/** 待发送载荷：繁忙时进入队列，当前回复结束后按会话依次发送 */
export type QueuedPayload = {
  text: string
  images: File[]
  attachments: File[]
  thinking: boolean
  accessMode: 'readonly' | 'workspace' | 'full'
  mode: 'chat' | 'agent'
  team?: boolean
  webSearch?: boolean
  skipUserMessage?: boolean
  skipModeGuard?: boolean
}

/** 排队中的消息：放在 store 中，切换页面（组件卸载）后队列不会丢失 */
export type QueuedSend = {
  id: string
  sessionId: string
  preview: string
  payload: QueuedPayload
}

/** 会话列表共享状态：左侧会话栏与对话页共用，避免各自维护一份 */
export const useChatStore = defineStore('chat', () => {
  const sessions = ref<ChatSession[]>([])
  const currentSessionId = ref('')
  const loading = ref(false)
  /** 正在推理的会话 id：侧边栏据此显示「推理中」 */
  const runningSessionIds = ref<string[]>([])
  /** 各会话的待发送队列：跨页面保留，避免切页后排队消息消失 */
  const sendQueue = ref<QueuedSend[]>([])

  async function refresh() {
    loading.value = true
    try {
      const res = await listSessions()
      sessions.value = res.data
    } finally {
      loading.value = false
    }
  }

  /** 拉取运行中会话；失败静默，不打断侧边栏轮询 */
  async function refreshRunning() {
    try {
      const res = await listActiveRuns()
      runningSessionIds.value = res.data.sessions.map((item) => item.session_id)
    } catch {
      /* 忽略：下次轮询会重试 */
    }
  }

  /** 用户主动停止后立即从「推理中」移除，不等下一轮轮询 */
  function clearRunning(sessionId: string) {
    runningSessionIds.value = runningSessionIds.value.filter((id) => id !== sessionId)
  }

  async function create(
    title = '新会话',
    modelConfigId: string | null = null,
    presetId: string | null = null
  ) {
    const res = await createSession({
      title,
      model_config_id: modelConfigId,
      preset_id: presetId
    })
    await refresh()
    return res.data
  }

  async function remove(id: string) {
    await deleteSession(id)
    // 会话删除后丢弃其排队消息与运行标记，避免残留队列无法发送
    sendQueue.value = sendQueue.value.filter((item) => item.sessionId !== id)
    clearRunning(id)
    await refresh()
  }

  async function rename(id: string, title: string) {
    await updateSession(id, { title })
    await refresh()
  }

  async function pin(id: string, pinned: boolean) {
    await updateSession(id, { pinned })
    await refresh()
  }

  /** 归档 / 恢复会话；归档后从当前列表隐藏 */
  async function archive(id: string, archived = true) {
    await updateSession(id, { archived })
    await refresh()
  }

  return {
    sessions,
    currentSessionId,
    loading,
    runningSessionIds,
    sendQueue,
    refresh,
    refreshRunning,
    clearRunning,
    create,
    remove,
    rename,
    pin,
    archive
  }
})
