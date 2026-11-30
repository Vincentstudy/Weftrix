<template>
  <div class="archive-view">
    <!-- 顶部：标题 + 搜索 + 刷新 -->
    <div class="archive-head">
      <div class="head-text">
        <strong>会话归档管理</strong>
        <small>共 {{ sessions.length }} 条会话 · 未归档 {{ activeSessions.length }} 条 · 已归档 {{ archivedSessions.length }} 条</small>
      </div>
      <div class="head-actions">
        <el-input
          v-model="keyword"
          placeholder="搜索标题或会话 ID"
          clearable
          :prefix-icon="Search"
          style="width: 220px"
        />
        <el-button :icon="Refresh" circle :loading="loading" @click="loadAll" />
      </div>
    </div>

    <!-- 已归档 / 未归档 Tab -->
    <el-tabs v-model="activeTab" class="archive-tabs">
      <el-tab-pane name="active">
        <template #label>
          <span class="tab-label">
            未归档
            <span class="tab-count">{{ activeSessions.length }}</span>
          </span>
        </template>
      </el-tab-pane>
      <el-tab-pane name="archived">
        <template #label>
          <span class="tab-label">
            已归档
            <span class="tab-count">{{ archivedSessions.length }}</span>
          </span>
        </template>
      </el-tab-pane>
    </el-tabs>

    <!-- 会话列表 -->
    <div v-loading="loading" class="archive-body">
      <el-empty
        v-if="!filteredSessions.length"
        :description="keyword ? '没有匹配的会话' : (activeTab === 'archived' ? '暂无归档会话' : '暂无未归档会话')"
      />

      <el-table v-else :data="filteredSessions" row-key="id" size="default">
        <el-table-column label="会话名称" min-width="200">
          <template #default="{ row }">
            <div class="session-cell">
              <el-icon :size="15"><FolderOpened v-if="row.archived" /><ChatLineSquare v-else /></el-icon>
              <span class="session-title" :title="row.title">{{ row.title || '未命名会话' }}</span>
              <el-tag v-if="row.will_archive && !row.archived" size="small" type="warning" effect="plain">
                待自动归档
              </el-tag>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="会话 ID" width="110">
          <template #default="{ row }">
            <span class="mono">{{ row.id.slice(0, 8) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="最后活跃" width="140">
          <template #default="{ row }">
            <span :class="{ 'text-warn': !row.archived && row.inactive_days >= cfg.inactive_days_threshold }">
              {{ fmtDate(row.last_message_at || row.created_at) }}
            </span>
            <div class="muted-xs">未活跃 {{ row.inactive_days }} 天</div>
          </template>
        </el-table-column>
        <el-table-column v-if="activeTab === 'archived'" label="归档时间" width="140">
          <template #default="{ row }">{{ fmtDate(row.archived_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="170" align="right">
          <template #default="{ row }">
            <el-button
              v-if="!row.archived"
              size="small"
              link
              type="primary"
              :icon="FolderAdd"
              @click="archiveOne(row)"
            >
              归档
            </el-button>
            <el-button
              v-else
              size="small"
              link
              type="primary"
              :icon="RefreshLeft"
              @click="restoreOne(row)"
            >
              恢复
            </el-button>
            <el-button size="small" link type="danger" :icon="Delete" @click="removeOne(row)">
              删除
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <!-- 自动维护面板 -->
    <div class="auto-panel">
      <div class="panel-title">自动维护</div>
      <div class="panel-desc">
        自动归档超过阈值未活动的会话；未启用时不会修改任何会话状态。
        活跃度以「最后一条消息时间」判定（无消息则以会话创建时间）。
      </div>

      <div class="panel-form">
        <el-checkbox v-model="cfg.enabled" />
        <span class="form-label">自动归档超过阈值未活动的会话</span>
        <span class="form-label-sub">未活跃天数阈值</span>
        <el-input-number
          v-model="cfg.inactive_days_threshold"
          :min="1"
          :max="3650"
          :disabled="!cfg.enabled"
          style="width: 110px"
        />
        <span class="muted">天</span>
      </div>

      <div class="panel-actions">
        <el-button :loading="saving" @click="saveCfg">保存配置</el-button>
        <el-button :loading="previewing" @click="preview">按当前配置预览</el-button>
        <el-button type="primary" :loading="running" @click="runNow">
          立即执行一次自动归档
        </el-button>
      </div>

      <div v-if="lastRunResult" class="run-result">
        <div>
          上次执行：共检查 {{ lastRunResult.checked }} 条未归档会话，新归档
          <b>{{ lastRunResult.archived_count }}</b> 条（阈值 {{ lastRunResult.threshold_days }} 天）
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  ChatLineSquare,
  Delete,
  FolderAdd,
  FolderOpened,
  Refresh,
  RefreshLeft,
  Search
} from '@element-plus/icons-vue'
import {
  getArchiveConfig,
  previewArchive,
  runArchiveNow,
  saveArchiveConfig,
  type ArchivePreviewItem,
  type ArchiveRunResult
} from '@/api/chat'
import { useChatStore } from '@/store/chat'

const chat = useChatStore()

const sessions = ref<ArchivePreviewItem[]>([])
const keyword = ref('')
const activeTab = ref<'active' | 'archived'>('active')
const loading = ref(false)
const saving = ref(false)
const previewing = ref(false)
const running = ref(false)

const cfg = ref({ enabled: false, inactive_days_threshold: 7 })
const lastRunResult = ref<ArchiveRunResult | null>(null)

const activeSessions = computed(() => sessions.value.filter((s) => !s.archived))
const archivedSessions = computed(() => sessions.value.filter((s) => s.archived))

const filteredSessions = computed(() => {
  const list = activeTab.value === 'active' ? activeSessions.value : archivedSessions.value
  const kw = keyword.value.trim().toLowerCase()
  if (!kw) return list
  return list.filter(
    (s) => (s.title || '').toLowerCase().includes(kw) || s.id.toLowerCase().includes(kw)
  )
})

onMounted(async () => {
  await Promise.all([loadCfg(), loadAll()])
})

async function loadCfg() {
  try {
    const res = await getArchiveConfig()
    cfg.value = {
      enabled: res.data.enabled,
      inactive_days_threshold: res.data.inactive_days_threshold
    }
  } catch {
    // 配置接口失败不阻塞页面
  }
}

async function loadAll() {
  loading.value = true
  try {
    const res = await previewArchive()
    sessions.value = res.data
  } catch (e: any) {
    sessions.value = []
    ElMessage.error(e?.response?.data?.detail || '加载会话列表失败')
  } finally {
    loading.value = false
  }
}

async function saveCfg() {
  saving.value = true
  try {
    await saveArchiveConfig(cfg.value)
    ElMessage.success('已保存自动维护配置')
    await loadAll()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || '保存失败')
  } finally {
    saving.value = false
  }
}

async function preview() {
  previewing.value = true
  try {
    const res = await previewArchive(cfg.value.inactive_days_threshold)
    sessions.value = res.data
    const willCount = res.data.filter((s) => s.will_archive).length
    ElMessage.info(`按当前阈值，共 ${willCount} 条未归档会话将被自动归档`)
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || '预览失败')
  } finally {
    previewing.value = false
  }
}

async function runNow() {
  running.value = true
  try {
    const res = await runArchiveNow(cfg.value)
    lastRunResult.value = res.data
    ElMessage.success(`本次执行归档了 ${res.data.archived_count} 条会话`)
    await loadAll()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || '执行失败')
  } finally {
    running.value = false
  }
}

async function archiveOne(row: ArchivePreviewItem) {
  await chat.archive(row.id, true)
  ElMessage.success('已归档')
  await loadAll()
}

async function restoreOne(row: ArchivePreviewItem) {
  await chat.archive(row.id, false)
  ElMessage.success('已恢复会话')
  await loadAll()
}

async function removeOne(row: ArchivePreviewItem) {
  try {
    await ElMessageBox.confirm(
      `确定彻底删除会话「${row.title || '未命名会话'}」？删除后无法恢复。`,
      '删除会话',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  await chat.remove(row.id)
  ElMessage.success('已删除')
  await loadAll()
}

function fmtDate(iso?: string | null) {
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
.archive-view {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 18px 20px;
}

.archive-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.head-text {
  display: flex;
  flex-direction: column;
  gap: 3px;

  strong {
    font-size: 14px;
    font-weight: 700;
    color: var(--app-text-1);
  }

  small {
    font-size: 11.5px;
    color: var(--app-text-3);
  }
}

.head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.archive-tabs {
  :deep(.el-tabs__header) {
    margin-bottom: 8px;
  }
}

.tab-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.tab-count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 20px;
  height: 18px;
  padding: 0 6px;
  border-radius: 9px;
  background: var(--app-surface-2, rgba(0, 0, 0, 0.06));
  font-size: 11px;
  font-weight: 600;
  line-height: 1;
  color: var(--app-text-3);
  font-variant-numeric: tabular-nums;
}

.archive-body {
  flex: 1;
  min-height: 220px;
}

.session-cell {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--app-primary);
}

.session-title {
  overflow: hidden;
  font-size: 13px;
  color: var(--app-text-1);
  white-space: nowrap;
  text-overflow: ellipsis;
}

.mono {
  font-size: 11.5px;
  color: var(--app-text-3);
  font-variant-numeric: tabular-nums;
}

.muted-xs {
  font-size: 11px;
  color: var(--app-text-3);
}

.text-warn {
  color: #e6a23c;
  font-weight: 500;
}

.auto-panel {
  margin-top: 12px;
  padding: 16px 18px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 8px;
}

.panel-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--app-text-1);
  margin-bottom: 4px;
}

.panel-desc {
  font-size: 12px;
  color: var(--app-text-3);
  margin-bottom: 14px;
}

.panel-form {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}

.form-label {
  font-size: 13px;
  color: var(--app-text-1);
}

.form-label-sub {
  font-size: 12px;
  color: var(--app-text-3);
  margin-left: 12px;
}

.muted {
  font-size: 12px;
  color: var(--app-text-3);
}

.panel-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}

.run-result {
  margin-top: 12px;
  padding: 8px 12px;
  background: rgba(64, 158, 255, 0.06);
  border-left: 3px solid var(--app-primary);
  font-size: 12px;
  color: var(--app-text-2);
  border-radius: 2px;
}
</style>
