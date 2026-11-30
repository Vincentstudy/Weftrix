<template>
  <el-popover
    v-model:visible="visible"
    trigger="click"
    placement="bottom-start"
    :width="320"
    popper-class="workspace-picker-popper"
  >
    <template #reference>
      <button
        type="button"
        class="ws-trigger"
        :class="{ bound: !isDefault }"
        data-testid="workspace-trigger"
        aria-label="选择工作区"
      >
        <el-icon class="ws-icon"><FolderOpened /></el-icon>
        <span class="ws-label" :title="displayName">{{ displayName }}</span>
        <el-icon class="ws-chevron"><ArrowDown /></el-icon>
      </button>
    </template>

    <div class="ws-pop">
      <div class="ws-head">
        <span class="ws-title">会话工作区</span>
        <span class="ws-current" :title="current?.root">{{ current?.root || '—' }}</span>
      </div>
      <div class="ws-actions">
        <el-button type="primary" size="small" :icon="FolderOpened" @click="openDialog">
          选择文件夹…
        </el-button>
        <el-button size="small" :disabled="isDefault" :loading="saving" @click="resetDefault">
          恢复默认
        </el-button>
      </div>
      <p class="ws-hint">绑定后 Agent 的文件读写都会落在这个文件夹，可在「工作区」页查看</p>
    </div>
  </el-popover>

  <el-dialog
    v-model="dialogVisible"
    title="选择工作区文件夹"
    width="560px"
    append-to-body
    class="ws-dialog"
    @opened="onDialogOpened"
  >
    <div class="ws-dialog-body">
      <div class="ws-pathbar">
        <el-button
          :icon="ArrowUp"
          circle
          size="small"
          :disabled="!browse.parent"
          @click="enterDir(browse.parent)"
        />
        <el-input
          v-model="pathInput"
          size="small"
          placeholder="输入文件夹绝对路径，回车跳转"
          @keyup.enter="jumpTo(pathInput)"
        />
        <el-button size="small" :icon="Refresh" @click="jumpTo(browse.path)" />
      </div>

      <div v-if="browse.roots.length" class="ws-quick">
        <span class="quick-label">快捷入口</span>
        <el-tag
          v-for="root in browse.roots"
          :key="root.path"
          size="small"
          effect="plain"
          class="quick-tag"
          @click="enterDir(root.path)"
        >
          {{ root.name }}
        </el-tag>
      </div>

      <el-scrollbar height="250px" class="ws-folder-scroll">
        <div class="ws-folder-list">
          <div
            v-for="dir in browse.items"
            :key="dir.path"
            class="ws-folder"
            @click="enterDir(dir.path)"
          >
            <el-icon><Folder /></el-icon>
            <span class="folder-name" :title="dir.path">{{ dir.name }}</span>
          </div>
          <div v-if="!browse.items.length" class="ws-empty">该目录下没有子文件夹</div>
        </div>
      </el-scrollbar>

      <div class="ws-create">
        <el-input
          v-model="newDir"
          size="small"
          placeholder="在当前目录新建文件夹，如 notes/2026"
          @keyup.enter="createFolder"
        />
        <el-button size="small" :loading="saving" @click="createFolder">新建</el-button>
      </div>

      <div class="ws-selected">
        已选择：<span class="selected-path">{{ browse.path || '未选择' }}</span>
      </div>
    </div>

    <template #footer>
      <el-button @click="dialogVisible = false">取消</el-button>
      <el-button
        type="primary"
        :disabled="!browse.path"
        :loading="saving"
        @click="confirmFolder"
      >
        使用此文件夹
      </el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import {
  ArrowDown,
  ArrowUp,
  Folder,
  FolderOpened,
  Refresh
} from '@element-plus/icons-vue'
import { bindSessionWorkspace, browseWorkspaceDirs, getSessionWorkspace } from '@/api/workspace'
import type { ChatSession, SessionWorkspace, WorkspaceDirs } from '@/types'

const props = defineProps<{ session: ChatSession | null }>()
const emit = defineEmits<{ (e: 'changed'): void }>()

const visible = ref(false)
const saving = ref(false)
const dialogVisible = ref(false)
const pathInput = ref('')
const newDir = ref('')
const current = ref<SessionWorkspace | null>(null)
const browse = ref<WorkspaceDirs>({ path: '', parent: null, roots: [], items: [] })

const isDefault = computed(() => current.value?.is_default !== false)
const displayName = computed(() => {
  if (isDefault.value) return '默认工作区'
  const path = current.value?.workspace_dir || ''
  return path.split(/[\\/]/).filter(Boolean).pop() || '工作区'
})

watch(
  () => props.session?.id,
  async (id) => {
    resetState()
    if (!id) return
    try {
      const res = await getSessionWorkspace(id)
      current.value = res.data
    } catch {
      current.value = null
    }
  },
  { immediate: true }
)

function resetState() {
  current.value = null
  browse.value = { path: '', parent: null, roots: [], items: [] }
  pathInput.value = ''
  newDir.value = ''
}

function joinPath(base: string, name: string) {
  return [base.replace(/[\\/]+$/, ''), name.replace(/^[\\/]+|[\\/]+$/g, '')]
    .filter(Boolean)
    .join('\\')
}

function openDialog() {
  visible.value = false
  dialogVisible.value = true
}

async function onDialogOpened() {
  // 先加载快捷入口，保证起始目录不存在时仍可导航
  try {
    const res = await browseWorkspaceDirs('')
    browse.value = res.data
  } catch {
    // 忽略，继续尝试当前工作区目录
  }
  const start = current.value?.root || ''
  if (start) await loadDirs(start)
}

async function jumpTo(path: string) {
  const target = (path || '').trim()
  if (!target) return
  await loadDirs(target)
}

async function enterDir(path: string | null) {
  if (!path) return
  await loadDirs(path)
}

async function loadDirs(path: string) {
  try {
    const res = await browseWorkspaceDirs(path)
    browse.value = res.data
    pathInput.value = res.data.path || path
  } catch {
    ElMessage.warning('无法打开该目录，请检查路径是否存在')
  }
}

async function bind(path: string | null, successText: string) {
  if (!props.session) {
    ElMessage.warning('请先选择或创建会话')
    return
  }
  saving.value = true
  try {
    const res = await bindSessionWorkspace(props.session.id, path)
    current.value = res.data
    ElMessage.success(successText)
    dialogVisible.value = false
    emit('changed')
  } finally {
    saving.value = false
  }
}

async function confirmFolder() {
  await bind(browse.value.path, '已切换工作区文件夹')
}

async function createFolder() {
  const name = newDir.value.trim()
  if (!name) {
    ElMessage.warning('请输入文件夹名')
    return
  }
  if (!browse.value.path) {
    ElMessage.warning('请先进入一个文件夹')
    return
  }
  await bind(joinPath(browse.value.path, name), '已创建并切换工作区')
  newDir.value = ''
}

async function resetDefault() {
  await bind(null, '已恢复默认工作区')
}
</script>

<style scoped lang="scss">
.ws-trigger {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 28px;
  max-width: 190px;
  padding: 0 9px;
  border: 1px solid var(--app-border);
  border-radius: 14px;
  background: var(--app-surface);
  color: var(--app-text-2);
  font-size: 12px;
  cursor: pointer;
  transition: all 0.15s;

  &:hover {
    border-color: var(--app-primary);
    color: var(--app-primary);
  }

  &.bound {
    border-color: transparent;
    background: var(--app-primary-softer);
    color: var(--app-primary);
  }

  .ws-icon {
    font-size: 14px;
    flex-shrink: 0;
  }

  .ws-label {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .ws-chevron {
    font-size: 11px;
    flex-shrink: 0;
    opacity: 0.7;
  }
}
</style>

<style lang="scss">
.workspace-picker-popper {
  padding: 12px !important;
}

.ws-pop {
  display: flex;
  flex-direction: column;
  gap: 10px;

  .ws-head {
    display: flex;
    flex-direction: column;
    gap: 2px;

    .ws-title {
      font-size: 13px;
      font-weight: 600;
      color: var(--app-text-1);
    }

    .ws-current {
      font-size: 11px;
      color: var(--app-text-3);
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
  }

  .ws-actions {
    display: flex;
    justify-content: space-between;
    gap: 8px;
  }

  .ws-hint {
    margin: 0;
    font-size: 11px;
    line-height: 1.5;
    color: var(--app-text-3);
  }
}

.ws-dialog {
  .ws-dialog-body {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }

  .ws-pathbar {
    display: flex;
    align-items: center;
    gap: 8px;
  }

  .ws-quick {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 6px;

    .quick-label {
      font-size: 12px;
      color: var(--app-text-3);
    }

    .quick-tag {
      cursor: pointer;
    }
  }

  .ws-folder-scroll {
    border: 1px solid var(--app-border);
    border-radius: var(--app-radius-sm);
  }

  .ws-folder-list {
    padding: 6px;
    min-height: 80px;
  }

  .ws-folder {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 7px 9px;
    border-radius: 6px;
    font-size: 13px;
    color: var(--app-text-1);
    cursor: pointer;

    &:hover {
      background: var(--app-surface-hover);
    }

    .folder-name {
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
  }

  .ws-empty {
    padding: 30px 0;
    text-align: center;
    font-size: 12px;
    color: var(--app-text-3);
  }

  .ws-create {
    display: flex;
    gap: 8px;
  }

  .ws-selected {
    padding: 8px 10px;
    border-radius: var(--app-radius-sm);
    background: var(--app-primary-softer);
    font-size: 12px;
    color: var(--app-text-2);

    .selected-path {
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      color: var(--app-primary);
      word-break: break-all;
    }
  }
}
</style>
