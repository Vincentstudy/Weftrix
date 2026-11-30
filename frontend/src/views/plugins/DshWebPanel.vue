<template>
  <div class="glass-card dsh-panel">
    <div class="dp-main">
      <span class="dp-dot" :class="dotClass" />
      <div class="dp-title">
        <strong>DSH 官方 Web GUI</strong>
        <small>加载 web profile 组合包，渲染 dsh.client 客户端扩展（如 dsh-web-all）</small>
      </div>

      <div class="dp-state">
        <span v-if="status?.starting" class="dp-state-text">启动中…</span>
        <template v-else-if="status?.running">
          <el-tag size="small" effect="plain" type="success" round>运行中</el-tag>
          <span class="dp-mono">:{{ status.port }}</span>
          <span class="dp-mono">{{ uptimeText }}</span>
        </template>
        <span v-else class="dp-state-text">{{ status?.error ? '启动异常' : '未启动' }}</span>
      </div>

      <div class="dp-actions">
        <el-button
          v-if="!status?.running"
          size="small"
          type="primary"
          :icon="VideoPlay"
          :loading="starting"
          @click="start(false)"
        >
          启动
        </el-button>
        <template v-else>
          <el-button size="small" :icon="CopyDocument" :disabled="!accessUrl" @click="copyUrl">
            复制访问地址
          </el-button>
          <el-button size="small" :icon="RefreshRight" :loading="starting" @click="start(true)">重启</el-button>
          <el-button size="small" :icon="VideoPause" :loading="stopping" @click="stop">停止</el-button>
        </template>
        <el-button size="small" link :icon="expanded ? ArrowUp : ArrowDown" @click="expanded = !expanded">
          详情
        </el-button>
      </div>
    </div>

    <el-collapse-transition>
      <div v-show="expanded" class="dp-detail">
        <el-alert
          v-if="status?.error"
          type="error"
          :closable="false"
          show-icon
          :title="status.error"
          class="dp-alert"
        />

        <div class="dp-row">
          <span class="dp-label">端口</span>
          <el-input-number
            v-model="port"
            :min="1"
            :max="65535"
            :disabled="status?.running"
            size="small"
            controls-position="right"
            class="dp-port"
          />
          <span class="dp-hint">端口占用时自动顺延；复制得到含 dsh token 的访问地址</span>
        </div>

        <div class="dp-row dp-row-wrap">
          <span class="dp-label">组合包</span>
          <el-tag v-for="b in status?.bundles || []" :key="b" size="small" effect="plain" round>{{ b }}</el-tag>
          <span v-if="!(status?.bundles || []).length" class="dp-hint">暂无组合包</span>
        </div>

        <div class="dp-row dp-row-top">
          <span class="dp-label">日志</span>
          <pre class="dp-log mono">{{ status?.log_tail || '暂无日志' }}</pre>
        </div>
      </div>
    </el-collapse-transition>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  ArrowDown,
  ArrowUp,
  CopyDocument,
  RefreshRight,
  VideoPause,
  VideoPlay
} from '@element-plus/icons-vue'
import { fetchDshWebStatus, startDshWeb, stopDshWeb } from '@/api/dshWeb'
import type { DshWebGuiStatus } from '@/types'

const status = ref<DshWebGuiStatus | null>(null)
const port = ref(3080)
const starting = ref(false)
const stopping = ref(false)
const expanded = ref(false)
let timer: number | undefined

const dotClass = computed(() => {
  if (status.value?.running) return 'ok'
  if (status.value?.error) return 'error'
  return 'idle'
})

/**
 * 唯一的访问地址来源：后端从 dsh 启动日志解析出的
 * http://127.0.0.1:<port>/?token=<token>。
 * 复制访问地址使用该地址，避免复制到丢失 token 的裸地址。
 */
const accessUrl = computed(() => {
  const url = status.value?.url ?? ''
  return url.includes('token=') ? url : ''
})

const uptimeText = computed(() => {
  const seconds = status.value?.uptime_s ?? 0
  if (seconds < 60) return `${seconds}s`
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ${seconds % 60}s`
  return `${Math.floor(seconds / 3600)}h ${Math.floor((seconds % 3600) / 60)}m`
})

function applyStatus(next: DshWebGuiStatus) {
  status.value = next
  if (next.running && next.port) {
    port.value = next.port
  } else if (next.default_port) {
    port.value = next.default_port
  }
}

async function refresh() {
  try {
    const res = await fetchDshWebStatus()
    applyStatus(res.data)
  } catch {
    // 请求异常由 axios 拦截器统一提示
  }
}

async function start(restart: boolean) {
  starting.value = true
  try {
    const res = await startDshWeb({ port: port.value, restart })
    applyStatus(res.data)
    if (res.data.running) {
      ElMessage.success(
        res.data.url
          ? `${restart ? 'DSH Web GUI 已重启' : 'DSH Web GUI 已启动'}，复制访问地址即可打开`
          : restart
            ? 'DSH Web GUI 已重启'
            : 'DSH Web GUI 已启动'
      )
    } else {
      ElMessage.error(res.data.error || '启动失败，请查看运行日志')
    }
  } catch {
    // 请求异常由 axios 拦截器统一提示
  } finally {
    starting.value = false
  }
}

async function stop() {
  stopping.value = true
  try {
    const res = await stopDshWeb()
    applyStatus(res.data)
    ElMessage.success('DSH Web GUI 已停止')
  } catch {
    // 请求异常由 axios 拦截器统一提示
  } finally {
    stopping.value = false
  }
}

async function copyUrl() {
  if (!accessUrl.value) return
  try {
    await navigator.clipboard.writeText(accessUrl.value)
    ElMessage.success('访问地址已复制（含 token）')
  } catch {
    ElMessage.info(accessUrl.value)
  }
}

onMounted(() => {
  refresh()
  timer = window.setInterval(() => {
    if (!starting.value && !stopping.value) refresh()
  }, 5000)
})

onUnmounted(() => {
  window.clearInterval(timer)
})
</script>

<style scoped lang="scss">
.dsh-panel {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px 16px;
}

.dp-main {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}

.dp-dot {
  flex-shrink: 0;
  width: 9px;
  height: 9px;
  border-radius: 50%;

  &.ok {
    background: #22c55e;
    box-shadow: 0 0 0 4px rgb(34 197 94 / 16%);
  }

  &.error {
    background: #ef4444;
    box-shadow: 0 0 0 4px rgb(239 68 68 / 16%);
  }

  &.idle {
    background: var(--app-text-3);
    box-shadow: 0 0 0 4px rgb(148 163 184 / 14%);
  }
}

.dp-title {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 1px;
  min-width: 0;

  strong {
    font-size: 13px;
    font-weight: 700;
    color: var(--app-text-1);
  }

  small {
    overflow: hidden;
    font-size: 11.5px;
    color: var(--app-text-3);
    text-overflow: ellipsis;
    white-space: nowrap;
  }
}

.dp-state {
  display: flex;
  flex-shrink: 0;
  gap: 6px;
  align-items: center;
  margin-left: auto;
}

.dp-state-text {
  font-size: 12px;
  color: var(--app-text-3);
}

.dp-mono {
  font-family: var(--app-font-mono, ui-monospace, SFMono-Regular, Menlo, monospace);
  font-size: 11.5px;
  color: var(--app-text-2);
}

.dp-actions {
  display: flex;
  flex-shrink: 0;
  gap: 8px;
  align-items: center;

  :deep(.el-button + .el-button) {
    margin-left: 0;
  }
}

.dp-detail {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding-top: 10px;
  border-top: 1px dashed var(--app-border);
}

.dp-alert {
  margin: 0;
}

.dp-row {
  display: flex;
  gap: 10px;
  align-items: center;
  min-width: 0;
}

.dp-row-wrap {
  flex-wrap: wrap;
}

.dp-row-top {
  align-items: flex-start;
}

.dp-label {
  flex-shrink: 0;
  width: 44px;
  font-size: 12px;
  color: var(--app-text-3);
}

.dp-port {
  width: 120px;
}

.dp-hint {
  font-size: 11.5px;
  color: var(--app-text-3);
}

.dp-log {
  flex: 1;
  max-height: 180px;
  padding: 8px 10px;
  margin: 0;
  overflow: auto;
  font-size: 11px;
  line-height: 1.55;
  color: var(--app-text-2);
  white-space: pre-wrap;
  word-break: break-all;
  background: var(--app-surface-hover);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-sm);
}
</style>
