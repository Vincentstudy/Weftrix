<template>
  <div class="page-container audit-view">
    <div class="page-header">
      <div class="title-wrap">
        <h2>系统审计</h2>
        <span class="subtitle">
          记录全部用户在各平台功能上的访问与操作 · 支持按用户、模块、结果与时间检索
        </span>
      </div>
      <div class="header-actions">
        <span v-if="overview.generated_at" class="sync-hint">
          更新于 {{ fmtClock(overview.generated_at) }}
        </span>
        <el-button :icon="Refresh" :loading="refreshing" @click="refreshAll">刷新</el-button>
      </div>
    </div>

    <!-- 今日概览 -->
    <div class="stat-grid">
      <div class="stat-card stat-card--blue">
        <span class="stat-icon"><el-icon :size="19"><Odometer /></el-icon></span>
        <div class="stat-body">
          <span class="stat-value">{{ formatNumber(overview.total_today) }}</span>
          <span class="stat-label">今日操作</span>
        </div>
        <span class="stat-foot">00:00 起</span>
      </div>
      <div class="stat-card stat-card--violet">
        <span class="stat-icon"><el-icon :size="19"><UserFilled /></el-icon></span>
        <div class="stat-body">
          <span class="stat-value">{{ formatNumber(overview.users_today) }}</span>
          <span class="stat-label">今日活跃用户</span>
        </div>
        <span class="stat-foot">去重账号</span>
      </div>
      <div class="stat-card stat-card--rose">
        <span class="stat-icon"><el-icon :size="19"><WarningFilled /></el-icon></span>
        <div class="stat-body">
          <span class="stat-value">{{ formatNumber(overview.errors_today) }}</span>
          <span class="stat-label">今日异常</span>
        </div>
        <span class="stat-foot">4xx / 5xx</span>
      </div>
      <div class="stat-card stat-card--slate">
        <span class="stat-icon"><el-icon :size="19"><Tickets /></el-icon></span>
        <div class="stat-body">
          <span class="stat-value">{{ formatNumber(overview.total_all) }}</span>
          <span class="stat-label">累计审计</span>
        </div>
        <span class="stat-foot">全部记录</span>
      </div>
    </div>

    <!-- 快捷模块筛选 -->
    <div v-if="overview.modules.length" class="module-strip">
      <span class="strip-label">近 7 天热门模块</span>
      <button
        v-for="m in overview.modules.slice(0, 8)"
        :key="m.name"
        type="button"
        class="module-chip"
        :class="[{ active: filters.module === m.name }, `tone-${moduleTone(m.name)}`]"
        @click="pickModule(m.name)"
      >
        {{ m.name }}
        <em>{{ m.count }}</em>
      </button>
    </div>

    <!-- 筛选区 -->
    <div class="filter-card">
      <el-input
        v-model="filters.keyword"
        class="filter-keyword"
        placeholder="搜索用户 / 接口 / 操作 / IP"
        clearable
        :prefix-icon="Search"
        @keyup.enter="search"
        @clear="search"
      />
      <el-select
        v-model="filters.username"
        class="filter-select"
        placeholder="全部用户"
        clearable
        filterable
        @change="search"
      >
        <el-option v-for="u in overview.users" :key="u.name" :label="u.name" :value="u.name">
          <span class="option-name">{{ u.name }}</span>
          <span class="option-count">{{ u.count }}</span>
        </el-option>
      </el-select>
      <el-select
        v-model="filters.module"
        class="filter-select"
        placeholder="全部模块"
        clearable
        @change="search"
      >
        <el-option v-for="m in moduleOptions" :key="m" :label="m" :value="m" />
      </el-select>
      <el-select
        v-model="filters.result"
        class="filter-select filter-select--sm"
        placeholder="全部结果"
        clearable
        @change="search"
      >
        <el-option label="成功" value="success" />
        <el-option label="异常" value="error" />
      </el-select>
      <el-date-picker
        v-model="range"
        class="filter-range"
        type="datetimerange"
        range-separator="~"
        start-placeholder="开始时间"
        end-placeholder="结束时间"
        :shortcuts="rangeShortcuts"
        unlink-panels
        @change="search"
      />
      <el-button type="primary" :icon="Search" @click="search">查询</el-button>
      <el-button @click="resetFilters">重置</el-button>
    </div>

    <!-- 审计记录 -->
    <div class="table-card art-card">
      <el-table
        v-loading="loading"
        :data="items"
        class="audit-table"
        highlight-current-row
        @row-click="openDetail"
      >
        <el-table-column label="时间" width="168">
          <template #default="{ row }">
            <span class="time-text" :title="row.created_at">{{ fmtTime(row.created_at) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="用户" width="150">
          <template #default="{ row }">
            <span class="user-cell">
              <span class="avatar">{{ (row.username || '?').slice(0, 1).toUpperCase() }}</span>
              <span class="user-name">{{ row.username || '—' }}</span>
            </span>
          </template>
        </el-table-column>
        <el-table-column label="模块" width="116">
          <template #default="{ row }">
            <span class="module-tag" :class="`tone-${moduleTone(row.module)}`">{{ row.module }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="116">
          <template #default="{ row }">
            <span class="action-text">{{ row.action }}</span>
          </template>
        </el-table-column>
        <el-table-column label="接口" min-width="250" show-overflow-tooltip>
          <template #default="{ row }">
            <span class="api-cell">
              <span class="method-tag" :class="`method-${row.method.toLowerCase()}`">
                {{ row.method }}
              </span>
              <span class="api-path">{{ row.path }}</span>
            </span>
          </template>
        </el-table-column>
        <el-table-column label="结果" width="104">
          <template #default="{ row }">
            <span class="status-pill" :class="row.status_code < 400 ? 'ok' : 'bad'">
              <i class="status-dot" />
              {{ row.status_code < 400 ? '成功' : '异常' }} {{ row.status_code }}
            </span>
          </template>
        </el-table-column>
        <el-table-column label="耗时" width="96" align="right">
          <template #default="{ row }">
            <span class="duration" :class="{ slow: row.duration_ms >= 2000 }">
              {{ row.duration_ms }} ms
            </span>
          </template>
        </el-table-column>
        <el-table-column label="IP" width="132">
          <template #default="{ row }">
            <span class="ip-text">{{ row.ip || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="" width="72" align="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click.stop="openDetail(row)">详情</el-button>
          </template>
        </el-table-column>
      </el-table>

      <div class="table-foot">
        <span class="foot-total">共 {{ formatNumber(total) }} 条记录</span>
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="pageSize"
          :total="total"
          :page-sizes="[20, 50, 100]"
          layout="sizes, prev, pager, next, jumper"
          background
          @current-change="loadLogs"
          @size-change="onSizeChange"
        />
      </div>
    </div>

    <!-- 详情抽屉 -->
    <el-drawer v-model="detailOpen" title="审计详情" size="440px" class="audit-detail">
      <template v-if="current">
        <div class="detail-head">
          <span class="module-tag" :class="`tone-${moduleTone(current.module)}`">
            {{ current.module }}
          </span>
          <span class="detail-action">{{ current.action }}</span>
          <span class="status-pill" :class="current.status_code < 400 ? 'ok' : 'bad'">
            <i class="status-dot" />{{ current.status_code }}
          </span>
        </div>
        <el-descriptions :column="1" border class="detail-desc">
          <el-descriptions-item label="发生时间">{{ fmtFull(current.created_at) }}</el-descriptions-item>
          <el-descriptions-item label="操作用户">{{ current.username || '—' }}</el-descriptions-item>
          <el-descriptions-item label="请求方法">
            <span class="method-tag" :class="`method-${current.method.toLowerCase()}`">
              {{ current.method }}
            </span>
          </el-descriptions-item>
          <el-descriptions-item label="接口路径">
            <span class="detail-path">{{ current.path }}</span>
          </el-descriptions-item>
          <el-descriptions-item label="查询参数">
            {{ current.query || '—' }}
          </el-descriptions-item>
          <el-descriptions-item label="响应耗时">{{ current.duration_ms }} ms</el-descriptions-item>
          <el-descriptions-item label="来源 IP">{{ current.ip || '—' }}</el-descriptions-item>
          <el-descriptions-item label="User-Agent">
            <span class="detail-ua">{{ current.user_agent || '—' }}</span>
          </el-descriptions-item>
        </el-descriptions>
        <div class="detail-actions">
          <el-button :icon="CopyDocument" size="small" @click="copyPath">复制接口路径</el-button>
        </div>
      </template>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  CopyDocument,
  Odometer,
  Refresh,
  Search,
  Tickets,
  UserFilled,
  WarningFilled
} from '@element-plus/icons-vue'
import {
  fetchAuditLogs,
  fetchAuditOverview,
  type AuditLogItem,
  type AuditOverview
} from '@/api/audit'

const loading = ref(false)
const refreshing = ref(false)
const items = ref<AuditLogItem[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const detailOpen = ref(false)
const current = ref<AuditLogItem | null>(null)
const range = ref<[Date, Date] | null>(null)

const filters = reactive({ username: '', module: '', result: '', keyword: '' })

const overview = ref<AuditOverview>({
  total_today: 0,
  users_today: 0,
  errors_today: 0,
  total_all: 0,
  modules: [],
  users: [],
  generated_at: ''
})

const moduleOptions = computed(() => overview.value.modules.map((m) => m.name))

const moduleToneMap: Record<string, string> = {
  对话: 'violet',
  会话: 'blue',
  运行轨迹: 'indigo',
  多Agent: 'pink',
  '多 Agent': 'pink',
  模型配置: 'purple',
  'Agent 预设': 'blue',
  MCP: 'slate',
  插件: 'indigo',
  插件运行: 'indigo',
  知识库: 'teal',
  LDAP: 'cyan',
  OIDC: 'cyan',
  权限管理: 'amber',
  记忆: 'teal',
  用量统计: 'slate',
  工作区: 'blue',
  登录认证: 'cyan',
  其他: 'slate'
}

const rangeShortcuts = [
  {
    text: '今天',
    value: () => {
      const start = new Date()
      start.setHours(0, 0, 0, 0)
      return [start, new Date()]
    }
  },
  { text: '近 7 天', value: () => [new Date(Date.now() - 7 * 864e5), new Date()] },
  { text: '近 30 天', value: () => [new Date(Date.now() - 30 * 864e5), new Date()] }
]

function moduleTone(name: string) {
  return moduleToneMap[name] || 'slate'
}

function formatNumber(value: number) {
  return (value || 0).toLocaleString('zh-CN')
}

function fmtTime(raw: string) {
  const date = new Date(raw)
  if (Number.isNaN(date.getTime())) return raw || '—'
  return date.toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false
  })
}

function fmtClock(raw: string) {
  const date = new Date(raw)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', hour12: false })
}

function fmtFull(raw: string) {
  const date = new Date(raw)
  if (Number.isNaN(date.getTime())) return raw || '—'
  return date.toLocaleString('zh-CN', { hour12: false })
}

async function loadOverview() {
  try {
    const res = await fetchAuditOverview()
    overview.value = res.data
  } catch {
    /* 错误提示由 axios 拦截器统一展示 */
  }
}

async function loadLogs() {
  loading.value = true
  try {
    const res = await fetchAuditLogs({
      username: filters.username,
      module: filters.module,
      result: filters.result,
      keyword: filters.keyword.trim(),
      start: range.value?.[0]?.toISOString() || '',
      end: range.value?.[1]?.toISOString() || '',
      page: page.value,
      page_size: pageSize.value
    })
    items.value = res.data.items
    total.value = res.data.total
  } catch {
    items.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
}

function search() {
  page.value = 1
  loadLogs()
}

function pickModule(name: string) {
  filters.module = filters.module === name ? '' : name
  search()
}

function resetFilters() {
  filters.username = ''
  filters.module = ''
  filters.result = ''
  filters.keyword = ''
  range.value = null
  page.value = 1
  loadLogs()
}

function onSizeChange(size: number) {
  pageSize.value = size
  page.value = 1
  loadLogs()
}

async function refreshAll() {
  refreshing.value = true
  try {
    await Promise.all([loadOverview(), loadLogs()])
  } finally {
    refreshing.value = false
  }
}

async function openDetail(row: AuditLogItem) {
  current.value = row
  detailOpen.value = true
}

async function copyPath() {
  if (!current.value) return
  try {
    await navigator.clipboard.writeText(current.value.path)
    ElMessage.success('接口路径已复制')
  } catch {
    ElMessage.warning('浏览器不支持自动复制，请手动选择')
  }
}

onMounted(() => {
  loadOverview()
  loadLogs()
})
</script>

<style scoped lang="scss">
.audit-view {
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
  align-items: center;
  gap: 10px;
}

.sync-hint {
  font-size: 11px;
  color: var(--app-text-3);
}

/* ---------------- 概览卡片 ---------------- */
.stat-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

.stat-card {
  position: relative;
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 14px 16px;
  overflow: hidden;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius);
  box-shadow: var(--app-shadow-sm);
  transition: transform 0.18s ease, box-shadow 0.18s ease;

  &::after {
    position: absolute;
    top: -28px;
    right: -22px;
    width: 90px;
    height: 90px;
    content: '';
    background: radial-gradient(circle, currentColor 0%, transparent 70%);
    opacity: 0.1;
  }

  &:hover {
    box-shadow: var(--app-shadow-md, var(--app-shadow-sm));
    transform: translateY(-2px);
  }
}

.stat-icon {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 40px;
  height: 40px;
  color: #fff;
  border-radius: 12px;
  box-shadow: 0 6px 16px -8px currentColor;
}

.stat-body {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.stat-value {
  font-size: 22px;
  font-weight: 700;
  color: var(--app-text-1);
  font-variant-numeric: tabular-nums;
  line-height: 1.15;
}

.stat-label {
  font-size: 12px;
  color: var(--app-text-3);
}

.stat-foot {
  position: absolute;
  right: 14px;
  bottom: 10px;
  font-size: 10px;
  color: var(--app-text-3);
  opacity: 0.75;
}

.stat-card--blue {
  color: #3b82f6;

  .stat-icon {
    background: linear-gradient(135deg, #3b82f6, #6366f1);
  }
}

.stat-card--violet {
  color: #8b5cf6;

  .stat-icon {
    background: linear-gradient(135deg, #8b5cf6, #d946ef);
  }
}

.stat-card--rose {
  color: #f43f5e;

  .stat-icon {
    background: linear-gradient(135deg, #fb7185, #ef4444);
  }
}

.stat-card--slate {
  color: #64748b;

  .stat-icon {
    background: linear-gradient(135deg, #64748b, #94a3b8);
  }
}

/* ---------------- 模块快捷筛选 ---------------- */
.module-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  padding: 10px 14px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius);
}

.strip-label {
  margin-right: 2px;
  font-size: 11px;
  font-weight: 600;
  color: var(--app-text-3);
  letter-spacing: 0.4px;
}

.module-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  font-family: inherit;
  font-size: 12px;
  color: var(--app-text-2);
  cursor: pointer;
  background: var(--app-fill, rgb(148 163 184 / 10%));
  border: 1px solid transparent;
  border-radius: 999px;
  transition: color 0.16s, background-color 0.16s, border-color 0.16s, transform 0.16s;

  em {
    font-size: 10.5px;
    font-style: normal;
    color: var(--app-text-3);
    font-variant-numeric: tabular-nums;
  }

  &:hover {
    transform: translateY(-1px);
    border-color: var(--app-primary-soft);
  }

  &.active {
    color: var(--app-primary);
    background: var(--app-primary-soft);
    border-color: var(--app-primary);
  }
}

/* ---------------- 筛选区 ---------------- */
.filter-card {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  padding: 12px 14px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius);
  box-shadow: var(--app-shadow-sm);
}

.filter-keyword {
  width: 240px;
}

.filter-select {
  width: 148px;
}

.filter-select--sm {
  width: 118px;
}

.filter-range {
  width: 340px !important;
}

.option-name {
  float: left;
}

.option-count {
  float: right;
  padding-left: 12px;
  font-size: 11px;
  color: var(--app-text-3);
}

/* ---------------- 表格 ---------------- */
.table-card {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 460px;
  padding: 6px 8px 10px;
}

.audit-table {
  width: 100%;
  cursor: pointer;

  :deep(.el-table__row) {
    transition: background-color 0.16s ease;
  }

  :deep(.el-table__cell) {
    padding: 9px 0;
  }
}

.time-text {
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 12px;
  color: var(--app-text-2);
  font-variant-numeric: tabular-nums;
}

.user-cell {
  display: inline-flex;
  gap: 8px;
  align-items: center;
  min-width: 0;
}

.avatar {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  font-size: 11px;
  font-weight: 600;
  color: #fff;
  background: linear-gradient(135deg, #6366f1, #8b5cf6);
  border-radius: 50%;
}

.user-name {
  overflow: hidden;
  font-size: 12.5px;
  font-weight: 500;
  color: var(--app-text-1);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.module-tag {
  display: inline-flex;
  align-items: center;
  padding: 2px 9px;
  font-size: 11.5px;
  font-weight: 500;
  border: 1px solid transparent;
  border-radius: 999px;
}

.tone-violet {
  color: #7c3aed;
  background: rgb(139 92 246 / 12%);
  border-color: rgb(139 92 246 / 25%);
}

.tone-blue {
  color: #2563eb;
  background: rgb(59 130 246 / 12%);
  border-color: rgb(59 130 246 / 25%);
}

.tone-indigo {
  color: #4f46e5;
  background: rgb(99 102 241 / 12%);
  border-color: rgb(99 102 241 / 25%);
}

.tone-purple {
  color: #9333ea;
  background: rgb(168 85 247 / 12%);
  border-color: rgb(168 85 247 / 25%);
}

.tone-teal {
  color: #0d9488;
  background: rgb(20 184 166 / 12%);
  border-color: rgb(20 184 166 / 25%);
}

.tone-cyan {
  color: #0891b2;
  background: rgb(6 182 212 / 12%);
  border-color: rgb(6 182 212 / 25%);
}

.tone-amber {
  color: #b45309;
  background: rgb(245 158 11 / 14%);
  border-color: rgb(245 158 11 / 28%);
}

.tone-orange {
  color: #c2410c;
  background: rgb(249 115 22 / 12%);
  border-color: rgb(249 115 22 / 25%);
}

.tone-pink {
  color: #db2777;
  background: rgb(236 72 153 / 12%);
  border-color: rgb(236 72 153 / 25%);
}

.tone-slate {
  color: #475569;
  background: rgb(100 116 139 / 12%);
  border-color: rgb(100 116 139 / 25%);
}

.action-text {
  font-size: 12.5px;
  color: var(--app-text-2);
}

.api-cell {
  display: inline-flex;
  gap: 8px;
  align-items: center;
  min-width: 0;
  max-width: 100%;
}

.method-tag {
  flex-shrink: 0;
  padding: 1px 7px;
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 10.5px;
  font-weight: 700;
  letter-spacing: 0.4px;
  border-radius: 5px;
}

.method-get {
  color: #2563eb;
  background: rgb(59 130 246 / 14%);
}

.method-post {
  color: #15803d;
  background: rgb(34 197 94 / 15%);
}

.method-put {
  color: #b45309;
  background: rgb(245 158 11 / 16%);
}

.method-patch {
  color: #0d9488;
  background: rgb(20 184 166 / 15%);
}

.method-delete {
  color: #dc2626;
  background: rgb(239 68 68 / 14%);
}

.api-path {
  overflow: hidden;
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 12px;
  color: var(--app-text-2);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.status-pill {
  display: inline-flex;
  gap: 5px;
  align-items: center;
  padding: 2px 9px;
  font-size: 11.5px;
  font-weight: 500;
  border-radius: 999px;

  .status-dot {
    width: 5px;
    height: 5px;
    border-radius: 50%;
  }

  &.ok {
    color: #15803d;
    background: rgb(34 197 94 / 12%);

    .status-dot {
      background: #16a34a;
    }
  }

  &.bad {
    color: #dc2626;
    background: rgb(239 68 68 / 12%);

    .status-dot {
      background: #ef4444;
    }
  }
}

.duration {
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 12px;
  color: var(--app-text-2);
  font-variant-numeric: tabular-nums;

  &.slow {
    font-weight: 600;
    color: #d97706;
  }
}

.ip-text {
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 12px;
  color: var(--app-text-3);
}

.table-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 10px 2px;
}

.foot-total {
  font-size: 12px;
  color: var(--app-text-3);
}

/* ---------------- 详情抽屉 ---------------- */
.detail-head {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  margin-bottom: 16px;
}

.detail-action {
  font-size: 14px;
  font-weight: 600;
  color: var(--app-text-1);
}

.detail-desc {
  :deep(.el-descriptions__label) {
    width: 92px;
    font-size: 12px;
    color: var(--app-text-3);
  }

  :deep(.el-descriptions__content) {
    font-size: 12.5px;
    color: var(--app-text-1);
    word-break: break-all;
  }
}

.detail-path {
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 12px;
}

.detail-ua {
  line-height: 1.6;
  color: var(--app-text-2);
}

.detail-actions {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}

@media (width <= 1280px) {
  .stat-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .filter-keyword {
    width: 200px;
  }

  .filter-range {
    width: 300px !important;
  }
}

@media (width <= 900px) {
  .stat-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .filter-keyword,
  .filter-select,
  .filter-select--sm,
  .filter-range {
    width: 100% !important;
  }
}
</style>
