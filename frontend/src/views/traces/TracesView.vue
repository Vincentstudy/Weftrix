<template>
  <div class="page-container traces-view">
    <div class="page-header">
      <div class="title-wrap">
        <h2>运行轨迹</h2>
        <span class="subtitle">按轮次回放每一次模型请求与工具调用</span>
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
        <el-select
          v-model="runId"
          placeholder="选择运行"
          style="width: 320px"
          :disabled="!runs.length"
          @change="loadTrajectory"
        >
          <el-option v-for="r in runs" :key="r.run_id" :value="r.run_id" :label="runLabel(r)" />
        </el-select>
        <el-switch v-model="follow" active-text="实时跟随" @change="onFollowChange" />
        <el-button :icon="Refresh" circle :loading="loading" @click="reload" />
      </div>
    </div>

    <template v-if="trajectory">
      <div class="stats-bar art-card">
        <div class="stat">
          <span class="stat-label">总时长</span>
          <span class="stat-value">{{ fmtDuration(trajectory.duration_ms) }}</span>
        </div>
        <div class="stat">
          <span class="stat-label">调用轮数</span>
          <span class="stat-value">{{ trajectory.round_count }}</span>
        </div>
        <div class="stat">
          <span class="stat-label">工具调用</span>
          <span class="stat-value">{{ trajectory.tool_call_count }}</span>
        </div>
        <div class="stat">
          <span class="stat-label">步骤数</span>
          <span class="stat-value">{{ trajectory.step_count }}</span>
        </div>
        <div class="stat stat-model">
          <span class="stat-label">模型</span>
          <span class="stat-value mono">{{ trajectory.model || '—' }}</span>
        </div>
        <div class="stat">
          <span class="stat-label">状态</span>
          <el-tag size="small" effect="plain" :type="statusType">{{ statusText }}</el-tag>
        </div>
      </div>

      <div class="trajectory-body">
        <div class="rounds-panel art-card">
          <el-scrollbar>
            <div v-for="round in trajectory.rounds" :key="round.index" class="round-group">
              <button class="round-head" @click="toggleRound(round.index)">
                <el-icon class="round-arrow" :class="{ collapsed: collapsed[round.index] }">
                  <ArrowRight />
                </el-icon>
                <span class="round-title">第 {{ round.index }} 轮</span>
                <span class="round-meta">
                  {{ round.step_count }} 步 · {{ fmtDuration(round.duration_ms) }}
                  <template v-if="round.tool_calls"> · {{ round.tool_calls }} 次工具调用</template>
                </span>
              </button>
              <div v-show="!collapsed[round.index]" class="round-steps">
                <div
                  v-for="(step, idx) in round.steps"
                  :key="step.seq ?? idx"
                  class="step-row"
                  :class="{ active: selected?.seq === step.seq, error: step.status === 'error' }"
                  @click="selected = step"
                >
                  <span class="step-dot" :style="{ background: kindColor(step.kind) }" />
                  <span class="step-title">{{ step.title }}</span>
                  <el-tag size="small" effect="plain" class="step-kind">{{ kindLabel(step.kind) }}</el-tag>
                  <span class="step-bar">
                    <i :style="{ width: barWidth(step.duration_ms), background: kindColor(step.kind) }" />
                  </span>
                  <span class="step-duration">{{ fmtDuration(step.duration_ms) }}</span>
                </div>
              </div>
            </div>
            <el-empty v-if="!trajectory.rounds.length" description="该运行暂无轨迹" />
          </el-scrollbar>
        </div>

        <div class="detail-panel art-card">
          <template v-if="selected">
            <div class="detail-head">
              <span class="detail-title">{{ selected.title }}</span>
              <el-tag size="small" effect="plain" :type="selected.status === 'error' ? 'danger' : 'info'">
                {{ kindLabel(selected.kind) }}
              </el-tag>
            </div>
            <div class="detail-meta">
              <div><span>开始时间</span>{{ fmtTime(selected.started_at) }}</div>
              <div><span>耗时</span>{{ fmtDuration(selected.duration_ms) }}</div>
              <div v-if="selected.meta?.tool"><span>工具</span>{{ selected.meta.tool }}</div>
              <div v-if="selected.meta?.finish_reason"><span>结束原因</span>{{ selected.meta.finish_reason }}</div>
              <div v-if="selected.meta?.image_count || selected.meta?.file_count">
                <span>附件</span>
                图片 {{ selected.meta.image_count || 0 }} · 附件 {{ selected.meta.file_count || 0 }}
              </div>
            </div>
            <el-scrollbar class="detail-scroll">
              <pre v-if="contentText" class="detail-content">{{ contentText }}</pre>
              <div v-else class="detail-empty">该步骤无附加内容</div>
            </el-scrollbar>
          </template>
          <div v-else class="detail-placeholder">选择左侧步骤查看详情</div>
        </div>
      </div>
    </template>

    <div v-else class="empty-card art-card">
      <el-empty :description="sessionId ? '该会话暂无运行轨迹' : '请先选择会话'" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { ArrowRight, Refresh } from '@element-plus/icons-vue'
import { listSessions } from '@/api/chat'
import { getRunTrajectory, listSessionRuns } from '@/api/traces'
import type { ChatSession, RunSummary, RunTrajectory, TrajectoryStep } from '@/types'

const KIND_META: Record<string, { label: string; color: string }> = {
  input: { label: '输入', color: '#5D87FF' },
  start: { label: '开始', color: '#909399' },
  llm: { label: '模型', color: '#7C6CF0' },
  tool_call: { label: '工具', color: '#B48DF3' },
  tool_result: { label: '结果', color: '#38C0FC' },
  reasoning: { label: '思考', color: '#8FD3B6' },
  answer: { label: '输出', color: '#60C041' },
  turn_end: { label: '结束', color: '#909399' },
  run_end: { label: '结束', color: '#909399' },
  reset: { label: '回退', color: '#E6A23C' },
  error: { label: '错误', color: '#F56C6C' },
  other: { label: '事件', color: '#909399' }
}

const sessions = ref<ChatSession[]>([])
const sessionId = ref('')
const runs = ref<RunSummary[]>([])
const runId = ref('')
const trajectory = ref<RunTrajectory | null>(null)
const selected = ref<TrajectoryStep | null>(null)
const loading = ref(false)
const follow = ref(false)
const collapsed = reactive<Record<number, boolean>>({})

let pollTimer: ReturnType<typeof setInterval> | null = null

const maxStepDuration = computed(() => {
  const all = trajectory.value?.rounds.flatMap((r) => r.steps) ?? []
  return Math.max(1, ...all.map((s) => s.duration_ms))
})

const statusText = computed(() => {
  const st = trajectory.value?.status
  if (st === 'running') return '进行中'
  if (st === 'error') return '失败'
  return '已完成'
})
const statusType = computed(() => {
  const st = trajectory.value?.status
  if (st === 'running') return 'warning'
  if (st === 'error') return 'danger'
  return 'success'
})
const contentText = computed(() => {
  const text = selected.value?.content ?? ''
  if (!text) return ''
  if (selected.value?.kind === 'other') {
    try {
      return JSON.stringify(JSON.parse(text), null, 2)
    } catch {
      return text
    }
  }
  return text
})

onMounted(async () => {
  const res = await listSessions()
  sessions.value = res.data
  const remembered = localStorage.getItem('chat.session_id')
  sessionId.value =
    (remembered && sessions.value.some((s) => s.id === remembered) && remembered) ||
    sessions.value[0]?.id ||
    ''
  if (sessionId.value) await loadRuns()
})

onBeforeUnmount(() => stopPolling())

async function loadRuns() {
  if (!sessionId.value) {
    runs.value = []
    trajectory.value = null
    return
  }
  const res = await listSessionRuns(sessionId.value)
  runs.value = res.data
  const keep = runId.value && runs.value.some((r) => r.run_id === runId.value)
  runId.value = keep ? runId.value : runs.value[0]?.run_id || ''
  if (runId.value) await loadTrajectory()
  else clearTrajectory()
}

async function loadTrajectory() {
  if (!runId.value) {
    clearTrajectory()
    return
  }
  loading.value = true
  try {
    const res = await getRunTrajectory(runId.value)
    const prevSeq = selected.value?.seq
    trajectory.value = res.data
    const all = res.data.rounds.flatMap((r) => r.steps)
    selected.value =
      all.find((s) => s.seq === prevSeq) || all.find((s) => s.kind === 'answer') || all[0] || null
  } catch {
    clearTrajectory()
  } finally {
    loading.value = false
  }
}

function clearTrajectory() {
  trajectory.value = null
  selected.value = null
}

function onSessionChange() {
  runId.value = ''
  loadRuns()
}

async function reload() {
  await loadRuns()
}

function toggleRound(index: number) {
  collapsed[index] = !collapsed[index]
}

// 实时跟随：每 2.5s 刷新运行列表与当前轨迹
function onFollowChange(val: boolean) {
  if (val) {
    loadRuns()
    pollTimer = setInterval(loadRuns, 2500)
  } else {
    stopPolling()
  }
}

function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer)
    pollTimer = null
  }
}

function runLabel(r: RunSummary) {
  const time = fmtTime(r.started_at)
  return `${time} · ${fmtDuration(r.duration_ms)} · ${r.round_count} 轮 / ${r.tool_call_count} 次调用`
}

function kindLabel(kind: string) {
  return KIND_META[kind]?.label ?? '事件'
}

function kindColor(kind: string) {
  return KIND_META[kind]?.color ?? '#909399'
}

function barWidth(ms: number) {
  const pct = Math.round((ms / maxStepDuration.value) * 100)
  return ms > 0 ? `${Math.max(4, pct)}%` : '0%'
}

function fmtDuration(ms: number) {
  if (!ms || ms < 0) return '0 ms'
  if (ms < 1000) return `${ms} ms`
  if (ms < 60000) return `${(ms / 1000).toFixed(1)} s`
  const min = Math.floor(ms / 60000)
  const sec = Math.round((ms % 60000) / 1000)
  return `${min}m ${sec}s`
}

function fmtTime(t: string) {
  if (!t) return '—'
  const d = new Date(t)
  return isNaN(d.getTime())
    ? t
    : d.toLocaleString('zh-CN', {
        hour12: false,
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit'
      })
}
</script>

<style scoped lang="scss">
.traces-view {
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

.stats-bar {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  gap: 30px;
  padding: 14px 22px;

  .stat {
    display: flex;
    flex-direction: column;
    gap: 3px;
  }

  .stat-label {
    font-size: 11.5px;
    color: var(--app-text-3);
  }

  .stat-value {
    font-size: 17px;
    font-weight: 650;
    color: var(--app-text-1);
    line-height: 1.2;
  }

  .stat-model .stat-value {
    font-size: 13px;
  }

  .mono {
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-weight: 500;
  }
}

.trajectory-body {
  flex: 1;
  min-height: 0;
  display: flex;
  gap: 14px;
}

.rounds-panel {
  flex: 1;
  min-width: 0;
  padding: 8px 6px 8px 10px;
  overflow: hidden;
}

.round-group {
  padding: 4px 4px 6px;

  & + .round-group {
    border-top: 1px dashed var(--app-border);
  }
}

.round-head {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 9px 8px;
  border: none;
  background: transparent;
  cursor: pointer;
  border-radius: 8px;
  text-align: left;
  transition: background 0.15s;

  &:hover {
    background: rgba(93, 135, 255, 0.06);
  }

  .round-arrow {
    font-size: 12px;
    color: var(--app-text-3);
    transition: transform 0.18s;

    &.collapsed {
      transform: rotate(-90deg);
    }
  }

  .round-title {
    font-size: 13px;
    font-weight: 650;
    color: var(--app-text-1);
  }

  .round-meta {
    font-size: 11.5px;
    color: var(--app-text-3);
  }
}

.round-steps {
  padding: 2px 0 4px 22px;
}

.step-row {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 6px 10px;
  border-radius: 8px;
  cursor: pointer;
  transition: background 0.15s;

  &:hover {
    background: rgba(93, 135, 255, 0.05);
  }

  &.active {
    background: rgba(93, 135, 255, 0.12);
    box-shadow: inset 2px 0 0 #5d87ff;
  }

  &.error .step-title {
    color: #f56c6c;
  }

  .step-dot {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    flex-shrink: 0;
  }

  .step-title {
    font-size: 12.5px;
    color: var(--app-text-1);
    max-width: 300px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .step-kind {
    flex-shrink: 0;
    transform: scale(0.88);
    transform-origin: left center;
  }

  .step-bar {
    flex: 1;
    min-width: 40px;
    height: 6px;
    border-radius: 999px;
    background: var(--app-border);
    overflow: hidden;

    i {
      display: block;
      height: 100%;
      border-radius: 999px;
      opacity: 0.75;
      transition: width 0.2s;
    }
  }

  .step-duration {
    flex-shrink: 0;
    width: 62px;
    text-align: right;
    font-size: 11.5px;
    font-variant-numeric: tabular-nums;
    color: var(--app-text-3);
  }
}

.detail-panel {
  width: 380px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  padding: 16px 18px;
  overflow: hidden;

  &.detail-placeholder {
    align-items: center;
    justify-content: center;
    font-size: 12.5px;
    color: var(--app-text-3);
  }
}

.detail-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--app-border);

  .detail-title {
    font-size: 13.5px;
    font-weight: 650;
    color: var(--app-text-1);
  }
}

.detail-meta {
  display: flex;
  flex-direction: column;
  gap: 5px;
  padding: 10px 0;
  font-size: 12px;
  color: var(--app-text-2);

  span {
    display: inline-block;
    width: 62px;
    color: var(--app-text-3);
  }
}

.detail-scroll {
  flex: 1;
  min-height: 0;

  .detail-content {
    margin: 0;
    padding: 10px 12px;
    border-radius: 8px;
    background: rgba(127, 127, 127, 0.06);
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 12px;
    line-height: 1.65;
    color: var(--app-text-1);
    white-space: pre-wrap;
    word-break: break-word;
  }

  .detail-empty {
    padding: 20px 0;
    text-align: center;
    font-size: 12px;
    color: var(--app-text-3);
  }
}

.empty-card {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
}
</style>
