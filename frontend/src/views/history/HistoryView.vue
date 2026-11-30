<template>
  <div class="page-container history-view">
    <div class="page-header">
      <div class="title-wrap">
        <h2>会话历史</h2>
        <span class="subtitle">
          共 {{ sessions.length }} 个会话 · 今日新增 {{ todayCount }} 个 · 点击卡片继续对话
        </span>
      </div>
      <div class="header-actions">
        <el-input
          v-model="keyword"
          placeholder="搜索标题或会话 ID"
          clearable
          :prefix-icon="Search"
          style="width: 220px"
        />
        <el-button :icon="Refresh" circle :loading="loading" @click="load" />
        <el-button type="primary" :icon="Plus" @click="startNew">新建对话</el-button>
      </div>
    </div>

    <div v-loading="loading" class="history-body">
      <div v-if="!filtered.length" class="empty-card art-card">
        <el-empty :description="keyword ? '没有匹配的会话' : '还没有会话，去对话页开始第一次交流'" />
      </div>

      <div v-else class="history-grid">
        <div
          v-for="s in filtered"
          :key="s.id"
          class="history-card art-card"
          @click="openSession(s.id)"
        >
          <div class="card-head">
            <span class="card-icon">
              <el-icon :size="17"><ChatDotRound /></el-icon>
            </span>
            <div class="card-title-wrap">
              <span class="card-title" :title="s.title">{{ s.title || '未命名会话' }}</span>
              <span class="card-id">{{ s.id.slice(0, 8) }}</span>
            </div>
            <el-button
              class="card-delete"
              link
              type="danger"
              :icon="Delete"
              @click.stop="remove(s)"
            />
          </div>

          <div class="card-tags">
            <span class="tag tag-preset">{{ presetName(s.preset_id) }}</span>
            <span class="tag">{{ modelName(s.model_config_id) }}</span>
          </div>

          <div class="card-foot">
            <span class="foot-item" :title="s.workspace_dir || '默认工作区'">
              <el-icon :size="12"><FolderOpened /></el-icon>
              {{ workspaceLabel(s) }}
            </span>
            <span class="foot-time">{{ fmtDate(s.created_at) }}</span>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { storeToRefs } from 'pinia'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  ChatDotRound,
  Delete,
  FolderOpened,
  Plus,
  Refresh,
  Search
} from '@element-plus/icons-vue'
import { listModels } from '@/api/models'
import { listPresets } from '@/api/presets'
import { useChatStore } from '@/store/chat'
import type { ChatSession, ModelConfig, Preset } from '@/types'

const router = useRouter()
const chat = useChatStore()
const { sessions } = storeToRefs(chat)
const models = ref<ModelConfig[]>([])
const presets = ref<Preset[]>([])
const keyword = ref('')
const loading = ref(false)

const filtered = computed(() => {
  const kw = keyword.value.trim().toLowerCase()
  if (!kw) return sessions.value
  return sessions.value.filter(
    (s) => (s.title || '').toLowerCase().includes(kw) || s.id.toLowerCase().includes(kw)
  )
})

const todayCount = computed(() => {
  const today = new Date().toDateString()
  return sessions.value.filter((s) => new Date(s.created_at).toDateString() === today).length
})

onMounted(load)

async function load() {
  loading.value = true
  try {
    const [, m, p] = await Promise.all([chat.refresh(), listModels(), listPresets()])
    models.value = m.data
    presets.value = p.data
  } finally {
    loading.value = false
  }
}

function openSession(id: string) {
  router.push({ path: '/chat', query: { session: id } })
}

async function startNew() {
  const session = await chat.create('新会话')
  ElMessage.success('已新建会话')
  router.push({ path: '/chat', query: { session: session.id } })
}

async function remove(s: ChatSession) {
  await ElMessageBox.confirm(`确定删除会话「${s.title || '未命名会话'}」？`, '提示', {
    type: 'warning'
  })
  await chat.remove(s.id)
  ElMessage.success('已删除')
  await load()
}

function presetName(id?: string | null) {
  return presets.value.find((p) => p.id === id)?.name ?? '默认预设'
}

function modelName(id?: string | null) {
  return models.value.find((m) => m.id === id)?.name ?? '默认模型'
}

function workspaceLabel(s: ChatSession) {
  const raw = (s.workspace_dir || '').trim()
  if (!raw) return '默认工作区'
  return raw.split(/[\\/]/).filter(Boolean).pop() || raw
}

function fmtDate(iso?: string) {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return '—'
  return d.toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false
  })
}
</script>

<style scoped lang="scss">
.history-view {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.title-wrap {
  display: flex;
  flex-direction: column;
  gap: 4px;

  h2 {
    margin: 0;
    font-size: 17px;
    font-weight: 700;
    color: var(--app-text-1);
  }

  .subtitle {
    font-size: 12px;
    color: var(--app-text-3);
  }
}

.header-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.history-body {
  flex: 1;
  min-height: 0;
}

.history-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
  gap: 12px;
}

.history-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  cursor: pointer;
  transition: border-color 0.18s, box-shadow 0.18s, transform 0.18s;

  &:hover {
    border-color: var(--app-primary-soft);
    box-shadow: var(--app-shadow-md, var(--app-shadow-sm));
    transform: translateY(-2px);

    .card-delete {
      opacity: 1;
    }
  }
}

.card-head {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.card-icon {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  color: var(--app-primary);
  background: var(--app-primary-softer);
  border-radius: 9px;
}

.card-title-wrap {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.card-title {
  overflow: hidden;
  font-size: 13.5px;
  font-weight: 600;
  color: var(--app-text-1);
  white-space: nowrap;
  text-overflow: ellipsis;
}

.card-id {
  font-size: 11px;
  color: var(--app-text-3);
  font-variant-numeric: tabular-nums;
}

.card-delete {
  flex-shrink: 0;
  opacity: 0;
  transition: opacity 0.18s;
}

.card-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.tag {
  padding: 2px 8px;
  font-size: 11px;
  color: var(--app-text-2);
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 999px;

  &.tag-preset {
    color: var(--app-primary);
    background: var(--app-primary-softer);
    border-color: transparent;
  }
}

.card-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding-top: 9px;
  font-size: 11.5px;
  color: var(--app-text-3);
  border-top: 1px dashed var(--app-border);
}

.foot-item {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  overflow: hidden;
  max-width: 60%;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.foot-time {
  font-variant-numeric: tabular-nums;
}

.empty-card {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100%;
}
</style>
