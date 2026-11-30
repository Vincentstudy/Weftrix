<template>
  <div class="member-session-view">
    <div class="ms-head">
      <button type="button" class="back-btn" @click="goBack">
        <el-icon><ArrowLeft /></el-icon>
        <span>返回</span>
      </button>
      <div class="ms-head-main">
        <span class="ms-crumb">{{ transcript?.team_name || '协作团队' }} · 成员会话</span>
        <span v-if="transcript" class="ms-goal" :title="transcript.goal">{{ transcript.goal }}</span>
      </div>
      <button type="button" class="board-btn" @click="goBoard">
        <el-icon><Share /></el-icon>
        <span>团队看板</span>
      </button>
    </div>

    <div v-if="loading" class="ms-loading">
      <el-skeleton :rows="8" animated />
    </div>

    <div v-else-if="error" class="ms-error">
      <el-icon><WarningFilled /></el-icon>
      <div>
        <strong>无法加载成员会话</strong>
        <p>{{ error }}</p>
      </div>
    </div>

    <template v-else-if="transcript">
      <!-- 成员信息 -->
      <section class="ms-hero">
        <div class="hero-avatar">{{ transcript.member.slice(0, 1) }}</div>
        <div class="hero-main">
          <div class="hero-name">
            <strong>{{ transcript.member }}</strong>
            <span class="hero-status" :class="transcript.status">
              <i class="status-dot" :class="transcript.status" />
              {{ memberStatusText(transcript.status) }}
            </span>
          </div>
          <div class="hero-role">{{ transcript.role || '团队成员' }}</div>
        </div>
        <div class="hero-meta">
          <div class="meta-item">
            <span class="meta-key">模型</span>
            <span class="meta-val">{{ transcript.model || '默认模型' }}</span>
          </div>
          <div class="meta-item">
            <span class="meta-key">任务</span>
            <span class="meta-val">
              {{ transcript.task_id ? `${transcript.task_id} · ${transcript.task_subject}` : '—' }}
            </span>
          </div>
          <div class="meta-item">
            <span class="meta-key">开始时间</span>
            <span class="meta-val">{{ formatTime(transcript.started_at) }}</span>
          </div>
        </div>
      </section>

      <!-- 队长分配的任务 -->
      <section class="ms-block">
        <div class="block-title">
          <el-icon><Promotion /></el-icon>
          <span>任务分配</span>
        </div>
        <pre v-if="transcript.prompt" class="prompt-text">{{ transcript.prompt }}</pre>
        <p v-else class="empty-tip">该运行未记录任务提示（早于成员会话回放功能上线）。</p>
      </section>

      <!-- 执行过程 -->
      <section class="ms-block">
        <div class="block-title">
          <el-icon><Clock /></el-icon>
          <span>执行过程</span>
          <span v-if="transcript.items.length" class="block-count">
            {{ transcript.items.length }} 条
          </span>
        </div>
        <div v-if="transcript.items.length" class="timeline">
          <div
            v-for="(item, index) in transcript.items"
            :key="index"
            class="tl-item"
            :class="item.kind"
          >
            <div class="tl-dot" />
            <div class="tl-body">
              <div v-if="item.kind === 'reasoning'" class="tl-label">思考</div>
              <div v-else-if="item.kind === 'content'" class="tl-label">输出</div>
              <div v-else-if="item.kind === 'tool'" class="tl-label">
                {{ item.phase === 'result' ? '工具结果' : '工具调用' }}
                <span class="tool-name">{{ item.tool }}</span>
                <span v-if="item.is_error" class="tool-err">失败</span>
              </div>
              <div v-else class="tl-label err">错误</div>
              <pre v-if="item.kind === 'tool'" class="tl-content">{{ item.content }}</pre>
              <pre v-else class="tl-content">{{ item.text }}</pre>
            </div>
          </div>
          <p v-if="transcript.truncated" class="empty-tip">
            轨迹过长，已展示前 {{ transcript.items.length }} 条。
          </p>
        </div>
        <p v-else class="empty-tip">没有记录到执行过程（可能是旧版本运行，或成员未产生流式事件）。</p>
      </section>

      <!-- 完整产出 -->
      <section class="ms-block">
        <div class="block-title">
          <el-icon><Document /></el-icon>
          <span>完整产出</span>
          <span v-if="transcript.output" class="block-count">{{ transcript.output.length }} 字</span>
        </div>
        <!-- eslint-disable-next-line vue/no-v-html -- 内容由 markdown-it（html:false）渲染，无原始 HTML -->
        <div
          v-if="transcript.output"
          class="output-text markdown-body"
          v-html="renderedOutput"
        />
        <p v-else class="empty-tip">该成员暂无产出。</p>
      </section>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import MarkdownIt from 'markdown-it'
import {
  ArrowLeft,
  Clock,
  Document,
  Promotion,
  Share,
  WarningFilled
} from '@element-plus/icons-vue'
import { getAgentTeamMemberTranscript } from '@/api/agentTeams'
import type { AgentTeamMemberTranscript } from '@/types'

const route = useRoute()
const router = useRouter()

// 成员产出是 Markdown 文本，渲染后避免看起来像原始日志/思考过程
const md = new MarkdownIt({ html: false, linkify: true, breaks: true, typographer: false })

const transcript = ref<AgentTeamMemberTranscript | null>(null)
const loading = ref(true)
const error = ref('')

const renderedOutput = computed(() => md.render(transcript.value?.output || ''))

const teamId = () => String(route.params.teamId || '')
const memberName = () => String(route.params.memberName || '')

async function load() {
  if (!teamId() || !memberName()) {
    error.value = '缺少团队或成员参数'
    loading.value = false
    return
  }
  loading.value = true
  error.value = ''
  try {
    const res = await getAgentTeamMemberTranscript(teamId(), memberName())
    transcript.value = res.data
  } catch (err) {
    const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail
    error.value = detail || '请稍后重试'
    transcript.value = null
  } finally {
    loading.value = false
  }
}

function goBack() {
  if (window.history.length > 1) router.back()
  else goBoard()
}

function goBoard() {
  router.push({ path: '/agent-teams', query: { team: teamId() } })
}

function memberStatusText(status: string): string {
  const map: Record<string, string> = {
    idle: '待命',
    working: '执行中',
    completed: '已完成',
    error: '失败'
  }
  return map[status] || status || '未知'
}

function formatTime(ms: number | null | undefined): string {
  if (!ms) return '—'
  const date = new Date(ms)
  if (Number.isNaN(date.getTime())) return '—'
  return date.toLocaleString('zh-CN', { hour12: false })
}

onMounted(load)
watch(() => [route.params.teamId, route.params.memberName], load)
</script>

<style scoped lang="scss">
.member-session-view {
  height: 100%;
  padding: 18px 22px 32px;
  overflow-y: auto;
  background: var(--app-bg);
}

.ms-head {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 14px;
}

.back-btn,
.board-btn {
  display: inline-flex;
  flex: 0 0 auto;
  gap: 4px;
  align-items: center;
  padding: 6px 12px;
  font-size: 12px;
  color: var(--app-text-2);
  cursor: pointer;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 8px;
  transition: all 0.16s ease;

  &:hover {
    color: #5b4cf0;
    border-color: rgb(91 76 240 / 40%);
  }
}

.ms-head-main {
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.ms-crumb {
  font-size: 13px;
  font-weight: 700;
  color: var(--app-text-1);
}

.ms-goal {
  overflow: hidden;
  font-size: 11.5px;
  color: var(--app-text-3);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.ms-loading,
.ms-error,
.ms-hero,
.ms-block {
  width: 100%;
  margin: 0 0 12px;
}

.ms-error {
  display: flex;
  gap: 10px;
  padding: 16px 18px;
  color: #b42318;
  background: var(--app-surface);
  border: 1px solid rgb(239 68 68 / 30%);
  border-radius: 12px;

  p {
    margin: 4px 0 0;
    font-size: 12px;
  }
}

.ms-hero {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 16px 18px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 14px;
}

.hero-avatar {
  display: flex;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  width: 46px;
  height: 46px;
  font-size: 18px;
  font-weight: 700;
  color: #5b4cf0;
  background: linear-gradient(135deg, rgb(91 76 240 / 18%), rgb(91 76 240 / 8%));
  border-radius: 12px;
}

.hero-main {
  flex: 0 0 auto;
  min-width: 0;
}

.hero-name {
  display: flex;
  gap: 8px;
  align-items: center;
  font-size: 15px;
  color: var(--app-text-1);
}

.hero-status {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  padding: 1px 8px;
  font-size: 10.5px;
  color: var(--app-text-3);
  background: rgb(100 116 139 / 10%);
  border-radius: 999px;

  &.completed {
    color: #15803d;
    background: rgb(22 163 74 / 12%);
  }

  &.working {
    color: #4f46e5;
    background: rgb(91 76 240 / 12%);
  }

  &.error {
    color: #b42318;
    background: rgb(239 68 68 / 12%);
  }
}

.status-dot {
  width: 5px;
  height: 5px;
  background: currentcolor;
  border-radius: 50%;
}

.hero-role {
  margin-top: 3px;
  font-size: 11.5px;
  color: var(--app-text-3);
}

.hero-meta {
  display: grid;
  flex: 1 1 auto;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
  min-width: 0;
}

.meta-item {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
  padding: 7px 10px;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 8px;
}

.meta-key {
  font-size: 10.5px;
  color: var(--app-text-3);
}

.meta-val {
  overflow: hidden;
  font-size: 12px;
  color: var(--app-text-1);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.ms-block {
  padding: 14px 18px 16px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 14px;
}

.block-title {
  display: flex;
  gap: 6px;
  align-items: center;
  margin-bottom: 10px;
  font-size: 12.5px;
  font-weight: 700;
  color: var(--app-text-1);
}

.block-count {
  margin-left: auto;
  font-size: 10.5px;
  font-weight: 400;
  color: var(--app-text-3);
}

.prompt-text {
  max-height: 360px;
  padding: 12px 14px;
  margin: 0;
  overflow: auto;
  font-family: inherit;
  font-size: 12.5px;
  line-height: 1.75;
  color: var(--app-text-1);
  white-space: pre-wrap;
  word-break: break-word;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-left: 3px solid rgb(91 76 240 / 55%);
  border-radius: 10px;
}

.output-text {
  max-height: 720px;
  padding: 14px 16px;
  margin: 0;
  overflow: auto;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 10px;
}

:deep(.markdown-body) {
  font-size: 13px;
  line-height: 1.75;
  color: var(--app-text-2);
  word-break: break-word;

  > :first-child {
    margin-top: 0;
  }

  > :last-child {
    margin-bottom: 0;
  }

  h1,
  h2,
  h3,
  h4,
  h5 {
    margin: 16px 0 8px;
    font-weight: 700;
    line-height: 1.45;
    color: var(--app-text-1);
  }

  h1 {
    padding-bottom: 6px;
    font-size: 17px;
    border-bottom: 1px solid var(--app-border);
  }

  h2 {
    font-size: 15px;
  }

  h3 {
    font-size: 13.5px;
  }

  p {
    margin: 8px 0;
  }

  ul,
  ol {
    padding-left: 20px;
    margin: 8px 0;
  }

  li {
    margin: 4px 0;
  }

  li::marker {
    color: var(--app-primary);
  }

  strong {
    color: var(--app-text-1);
  }

  a {
    color: var(--app-primary);
    text-decoration: none;
    word-break: break-all;

    &:hover {
      text-decoration: underline;
    }
  }

  code {
    padding: 1px 5px;
    font-family: ui-monospace, sfmono-regular, menlo, consolas, monospace;
    font-size: 12px;
    color: #c7d2fe;
    background: var(--app-surface-hover);
    border-radius: 4px;
  }

  pre {
    padding: 10px 12px;
    margin: 10px 0;
    overflow: auto;
    background: var(--app-surface-hover);
    border: 1px solid var(--app-border);
    border-radius: 8px;

    code {
      padding: 0;
      color: var(--app-text-2);
      background: transparent;
    }
  }

  blockquote {
    padding: 6px 12px;
    margin: 8px 0;
    color: var(--app-text-3);
    background: var(--app-surface-hover);
    border-left: 3px solid var(--app-border-strong);
    border-radius: 0 6px 6px 0;
  }

  table {
    display: block;
    width: max-content;
    max-width: 100%;
    margin: 10px 0;
    overflow-x: auto;
    font-size: 12.5px;
    border-collapse: collapse;
  }

  th,
  td {
    padding: 6px 10px;
    text-align: left;
    border: 1px solid var(--app-border);
  }

  th {
    font-weight: 600;
    color: var(--app-text-1);
    background: var(--app-surface-hover);
  }

  hr {
    margin: 14px 0;
    border: 0;
    border-top: 1px solid var(--app-border);
  }
}

.timeline {
  display: flex;
  flex-direction: column;
  gap: 0;
}

.tl-item {
  position: relative;
  display: flex;
  gap: 10px;
  padding-left: 4px;

  &::before {
    position: absolute;
    top: 14px;
    bottom: 0;
    left: 8px;
    width: 1px;
    content: '';
    background: var(--app-border);
  }

  &:last-child::before {
    display: none;
  }
}

.tl-dot {
  position: relative;
  z-index: 1;
  flex: 0 0 auto;
  width: 9px;
  height: 9px;
  margin-top: 9px;
  background: #94a3b8;
  border: 2px solid var(--app-surface);
  border-radius: 50%;
}

.tl-item.reasoning .tl-dot {
  background: #a855f7;
}

.tl-item.content .tl-dot {
  background: #5b4cf0;
}

.tl-item.tool .tl-dot {
  background: #0d9488;
}

.tl-item.error .tl-dot {
  background: #ef4444;
}

.tl-body {
  flex: 1 1 auto;
  min-width: 0;
  padding: 6px 0 14px;
}

.tl-label {
  display: flex;
  gap: 6px;
  align-items: center;
  margin-bottom: 4px;
  font-size: 11px;
  font-weight: 700;
  color: var(--app-text-3);

  &.err {
    color: #b42318;
  }
}

.tool-name {
  padding: 0 6px;
  font-weight: 600;
  color: #0f766e;
  background: rgb(13 148 136 / 12%);
  border-radius: 999px;
}

.tool-err {
  color: #b42318;
}

.tl-content {
  margin: 0;
  font-family: inherit;
  font-size: 12.5px;
  line-height: 1.75;
  color: var(--app-text-2);
  white-space: pre-wrap;
  word-break: break-word;
}

.tl-item.reasoning .tl-content {
  color: var(--app-text-3);
}

.tl-item.tool .tl-content {
  padding: 8px 10px;
  font-size: 11.5px;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 8px;
}

.tl-item.error .tl-content {
  color: #b42318;
}

.empty-tip {
  margin: 0;
  font-size: 12px;
  color: var(--app-text-3);
}

@media (max-width: 760px) {
  .ms-hero {
    flex-wrap: wrap;
  }

  .hero-meta {
    grid-template-columns: minmax(0, 1fr);
    flex-basis: 100%;
  }
}
</style>
