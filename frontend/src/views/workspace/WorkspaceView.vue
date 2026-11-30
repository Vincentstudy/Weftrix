<template>
  <div class="page-container workspace-view">
    <div class="page-header">
      <div class="title-wrap">
        <h2>工作区</h2>
        <p class="subtitle">Agent 在会话内创建的文件，按会话隔离存放，可在线预览与下载</p>
      </div>
      <div class="header-actions">
        <el-select
          v-model="sessionId"
          placeholder="选择会话"
          filterable
          style="width: 240px"
          @change="onSessionChange"
        >
          <el-option
            v-for="s in sessions"
            :key="s.id"
            :label="`${s.title || '未命名会话'} (${s.id.slice(0, 8)}…)`"
            :value="s.id"
          />
        </el-select>
        <el-button :icon="Refresh" circle :loading="loading" @click="reload" />
      </div>
    </div>

    <div v-if="!sessionId" class="empty-card art-card">
      <el-empty description="还没有会话，请先在「对话」页发起一次对话" />
    </div>

    <div v-else class="workspace-body">
      <div class="files-panel art-card">
        <div class="panel-head">
          <el-button v-if="currentPath" link size="small" :icon="ArrowLeft" @click="goUp">
            上级
          </el-button>
          <span class="path-crumb">/{{ currentPath }}</span>
          <span class="entry-count">{{ listing?.items.length ?? 0 }} 项</span>
        </div>
        <el-scrollbar class="panel-scroll">
          <div v-loading="loading" class="entry-list">
            <div
              v-for="item in listing?.items ?? []"
              :key="item.path"
              class="entry-row"
              :class="{ active: selectedPath === item.path }"
              @click="onEntryClick(item)"
            >
              <el-icon class="entry-icon" :class="{ dir: item.is_dir }">
                <Folder v-if="item.is_dir" />
                <Document v-else />
              </el-icon>
              <span class="entry-name">{{ item.name }}</span>
              <span class="entry-size">{{ item.is_dir ? '目录' : fmtSize(item.size) }}</span>
              <el-button
                class="entry-del"
                link
                type="danger"
                size="small"
                :icon="Delete"
                @click.stop="handleDelete(item)"
              />
            </div>
            <el-empty
              v-if="!loading && !(listing?.items.length ?? 0)"
              description="该会话工作区暂无文件"
              :image-size="70"
            />
          </div>
        </el-scrollbar>
        <div class="panel-foot">
          <span class="root-path" :title="summary?.root">{{ summary?.root || '—' }}</span>
          <span class="foot-stats">
            {{ summary?.file_count ?? 0 }} 个文件 · {{ fmtSize(summary?.total_size ?? 0) }}
          </span>
        </div>
      </div>

      <div class="preview-panel art-card">
        <template v-if="file">
          <div class="preview-head">
            <div class="preview-title">
              <el-icon><Document /></el-icon>
              <span>{{ file.path }}</span>
            </div>
            <div class="preview-meta">
              <span>{{ fmtSize(file.size) }}</span>
              <el-tag v-if="file.truncated" size="small" type="warning" effect="plain">
                已截断
              </el-tag>
              <el-button size="small" :icon="Download" @click="handleDownload">下载</el-button>
            </div>
          </div>
          <el-scrollbar class="preview-scroll">
            <pre class="preview-content">{{ file.content }}</pre>
          </el-scrollbar>
        </template>
        <div v-else class="preview-placeholder">
          <el-icon class="ph-icon"><FolderOpened /></el-icon>
          <p>选择左侧文件查看内容</p>
          <p class="ph-tip">在对话中让 Agent 新建文件后，点击刷新即可查看</p>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  ArrowLeft,
  Delete,
  Document,
  Download,
  Folder,
  FolderOpened,
  Refresh
} from '@element-plus/icons-vue'
import { listSessions } from '@/api/chat'
import {
  deleteWorkspaceEntry,
  downloadWorkspaceFile,
  getWorkspaceSummary,
  listWorkspaceFiles,
  readWorkspaceFile
} from '@/api/workspace'
import type {
  ChatSession,
  WorkspaceEntry,
  WorkspaceFile,
  WorkspaceListing,
  WorkspaceSummary
} from '@/types'

const sessions = ref<ChatSession[]>([])
const sessionId = ref('')
const currentPath = ref('')
const listing = ref<WorkspaceListing | null>(null)
const summary = ref<WorkspaceSummary | null>(null)
const file = ref<WorkspaceFile | null>(null)
const selectedPath = ref('')
const loading = ref(false)

onMounted(async () => {
  const res = await listSessions()
  sessions.value = res.data
  const remembered = localStorage.getItem('chat.session_id')
  sessionId.value =
    (remembered && sessions.value.some((s) => s.id === remembered) && remembered) ||
    sessions.value[0]?.id ||
    ''
  if (sessionId.value) await loadAll()
})

async function loadAll() {
  if (!sessionId.value) return
  loading.value = true
  try {
    const [listRes, summaryRes] = await Promise.all([
      listWorkspaceFiles(sessionId.value, currentPath.value),
      getWorkspaceSummary(sessionId.value)
    ])
    listing.value = listRes.data
    summary.value = summaryRes.data
  } finally {
    loading.value = false
  }
}

async function loadListing() {
  if (!sessionId.value) return
  loading.value = true
  try {
    const res = await listWorkspaceFiles(sessionId.value, currentPath.value)
    listing.value = res.data
  } finally {
    loading.value = false
  }
}

function onSessionChange() {
  currentPath.value = ''
  file.value = null
  selectedPath.value = ''
  loadAll()
}

function reload() {
  loadAll()
  if (file.value) openFile(file.value.path)
}

function goUp() {
  const parts = currentPath.value.split('/').filter(Boolean)
  parts.pop()
  currentPath.value = parts.join('/')
  loadListing()
}

async function onEntryClick(item: WorkspaceEntry) {
  if (item.is_dir) {
    currentPath.value = item.path
    selectedPath.value = ''
    file.value = null
    await loadListing()
    return
  }
  await openFile(item.path)
}

async function openFile(path: string) {
  if (!sessionId.value) return
  selectedPath.value = path
  try {
    const res = await readWorkspaceFile(sessionId.value, path)
    if (res.data.binary) {
      ElMessage.warning('该文件为二进制内容，暂不支持在线预览，可下载查看')
      file.value = { ...res.data, content: '（二进制文件，暂不支持预览）' }
      return
    }
    file.value = res.data
  } catch {
    file.value = null
  }
}

async function handleDelete(item: WorkspaceEntry) {
  await ElMessageBox.confirm(
    item.is_dir ? `确定删除目录「${item.name}」及其内容？` : `确定删除文件「${item.name}」？`,
    '删除确认',
    { type: 'warning' }
  )
  await deleteWorkspaceEntry(sessionId.value, item.path)
  ElMessage.success('已删除')
  if (selectedPath.value === item.path || selectedPath.value.startsWith(`${item.path}/`)) {
    file.value = null
    selectedPath.value = ''
  }
  await loadAll()
}

async function handleDownload() {
  if (!file.value) return
  await downloadWorkspaceFile(sessionId.value, file.value.path)
}

function fmtSize(size: number) {
  if (!size) return '0 B'
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / 1024 / 1024).toFixed(1)} MB`
}
</script>

<style scoped lang="scss">
.workspace-view {
  height: 100%;
  display: flex;
  flex-direction: column;
  gap: 14px;
  overflow: hidden;

  .page-header {
    flex-shrink: 0;
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 16px;
  }

  .title-wrap {
    display: flex;
    flex-direction: column;
    gap: 4px;

    h2 {
      margin: 0;
    }

    .subtitle {
      margin: 0;
      font-size: 12px;
      color: var(--app-text-3);
    }
  }

  .header-actions {
    display: flex;
    align-items: center;
    gap: 10px;
  }
}

.empty-card {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
}

.workspace-body {
  flex: 1;
  min-height: 0;
  display: flex;
  gap: 14px;
}

.files-panel {
  width: 380px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  padding: 12px 10px 10px;
  overflow: hidden;
}

.panel-head {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 6px 8px;
  border-bottom: 1px solid var(--app-border);

  .path-crumb {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 12px;
    color: var(--app-text-2);
  }

  .entry-count {
    flex-shrink: 0;
    font-size: 11.5px;
    color: var(--app-text-3);
  }
}

.panel-scroll {
  flex: 1;
  min-height: 0;
}

.entry-list {
  padding: 6px 2px;
  min-height: 120px;
}

.entry-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 8px;
  border-radius: 8px;
  cursor: pointer;
  transition: background-color 0.15s;

  &:hover {
    background: var(--app-surface-hover);
  }

  &.active {
    background: var(--app-primary-softer);
    box-shadow: inset 2px 0 0 var(--app-primary);
  }

  .entry-icon {
    flex-shrink: 0;
    font-size: 15px;
    color: var(--app-text-3);

    &.dir {
      color: #e6a23c;
    }
  }

  .entry-name {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    font-size: 12.5px;
    color: var(--app-text-1);
  }

  .entry-size {
    flex-shrink: 0;
    font-size: 11px;
    color: var(--app-text-3);
    font-variant-numeric: tabular-nums;
  }

  .entry-del {
    flex-shrink: 0;
    opacity: 0;
    transition: opacity 0.15s;
  }

  &:hover .entry-del {
    opacity: 1;
  }
}

.panel-foot {
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 8px 6px 2px;
  border-top: 1px dashed var(--app-border);
  font-size: 11px;
  color: var(--app-text-3);

  .root-path {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  }
}

.preview-panel {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  padding: 14px 16px;
  overflow: hidden;
}

.preview-head {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--app-border);

  .preview-title {
    display: flex;
    align-items: center;
    gap: 6px;
    min-width: 0;
    font-size: 13px;
    font-weight: 600;
    color: var(--app-text-1);

    span {
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-weight: 500;
    }
  }

  .preview-meta {
    flex-shrink: 0;
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 11.5px;
    color: var(--app-text-3);
  }
}

.preview-scroll {
  flex: 1;
  min-height: 0;
}

.preview-content {
  margin: 10px 0 0;
  padding: 12px 14px;
  border-radius: 8px;
  background: rgb(127 127 127 / 6%);
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12.5px;
  line-height: 1.7;
  color: var(--app-text-1);
  white-space: pre-wrap;
  word-break: break-word;
}

.preview-placeholder {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 4px;
  color: var(--app-text-3);

  .ph-icon {
    font-size: 34px;
    opacity: 0.5;
  }

  p {
    margin: 0;
    font-size: 13px;
  }

  .ph-tip {
    font-size: 11.5px;
  }
}
</style>
