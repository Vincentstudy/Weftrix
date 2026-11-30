<template>
  <div class="oa-view">
    <div class="oa-head">
      <div class="head-text">
        <strong>开放平台 API</strong>
        <small>
          {{ catalog?.title }} {{ catalog?.version }} · 共 {{ catalog?.total ?? 0 }} 个接口 /
          {{ catalog?.groups.length ?? 0 }} 个模块
        </small>
      </div>
      <div class="head-actions">
        <el-input
          v-model="keyword"
          placeholder="搜索路径或接口说明"
          clearable
          :prefix-icon="Search"
          style="width: 210px"
        />
        <el-button :icon="Document" @click="openDocs('/docs')">接口文档</el-button>
      </div>
    </div>

    <div class="access-card">
      <div class="access-row">
        <span class="step-no">1</span>
        <span class="access-label">获取令牌</span>
        <code class="access-code">POST /api/auth/login</code>
        <el-button link type="primary" :icon="CopyDocument" @click="copyLoginCurl">
          复制登录 cURL
        </el-button>
      </div>
      <div class="access-row">
        <span class="step-no">2</span>
        <span class="access-label">携带令牌</span>
        <code class="access-code">Authorization: Bearer &lt;token&gt;</code>
      </div>
      <div class="access-row">
        <span class="step-no">3</span>
        <span class="access-label">Base URL</span>
        <code class="access-code">{{ origin }}/api</code>
        <el-button link type="primary" :icon="CopyDocument" @click="copyText(`${origin}/api`)">
          复制
        </el-button>
      </div>
    </div>

    <div v-loading="loading" class="oa-body">
      <el-empty v-if="!loading && !filteredGroups.length" description="没有匹配的接口" />

      <section v-for="group in filteredGroups" :key="group.key" class="oa-group">
        <div class="group-head">
          <span class="group-title">{{ group.label }}</span>
          <span class="group-count">{{ group.endpoints.length }}</span>
        </div>

        <div class="ep-list">
          <div v-for="ep in group.endpoints" :key="ep.method + ep.path" class="ep-row">
            <span class="method" :class="ep.method.toLowerCase()">{{ ep.method }}</span>
            <span class="ep-path" :title="ep.path">{{ ep.path }}</span>
            <span class="ep-summary" :title="ep.summary">{{ ep.summary || '—' }}</span>
            <span class="ep-badge" :class="ep.auth ? 'is-auth' : 'is-public'">
              {{ ep.auth ? '令牌' : '公开' }}
            </span>
            <el-tooltip content="复制 cURL" placement="top">
              <el-icon class="ep-action" :size="14" @click="copyCurl(ep)">
                <CopyDocument />
              </el-icon>
            </el-tooltip>
            <el-tooltip content="查看接口文档" placement="top">
              <el-icon class="ep-action" :size="14" @click="openDocs(ep.docs_url)">
                <Document />
              </el-icon>
            </el-tooltip>
          </div>
        </div>
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { CopyDocument, Document, Search } from '@element-plus/icons-vue'
import { getApiCatalog } from '@/api/openapi'
import type { ApiCatalog, ApiEndpoint, ApiGroup } from '@/api/openapi'

const catalog = ref<ApiCatalog | null>(null)
const keyword = ref('')
const loading = ref(false)
const origin = window.location.origin

const filteredGroups = computed<ApiGroup[]>(() => {
  const groups = catalog.value?.groups ?? []
  const kw = keyword.value.trim().toLowerCase()
  if (!kw) return groups
  return groups
    .map((group) => ({
      ...group,
      endpoints: group.endpoints.filter(
        (ep) =>
          ep.path.toLowerCase().includes(kw) ||
          (ep.summary || '').toLowerCase().includes(kw) ||
          ep.method.toLowerCase().includes(kw)
      )
    }))
    .filter((group) => group.endpoints.length > 0)
})

onMounted(load)

async function load() {
  loading.value = true
  try {
    const res = await getApiCatalog()
    catalog.value = res.data
  } finally {
    loading.value = false
  }
}

function curlFor(ep: ApiEndpoint) {
  const token = localStorage.getItem('aiops_token') || '<token>'
  return [
    `curl -X ${ep.method} "${origin}${ep.path}"`,
    `  -H "Authorization: Bearer ${token}"`,
    '  -H "Content-Type: application/json"'
  ].join(' \\\n')
}

function loginCurl() {
  return [
    `curl -X POST "${origin}/api/auth/login"`,
    '  -H "Content-Type: application/json"',
    '  -d \'{"username":"admin","password":"admin123"}\''
  ].join(' \\\n')
}

async function copyCurl(ep: ApiEndpoint) {
  await copyText(curlFor(ep), '已复制 cURL 命令')
}

async function copyLoginCurl() {
  await copyText(loginCurl(), '已复制登录 cURL')
}

async function copyText(text: string, message = '已复制') {
  try {
    await navigator.clipboard.writeText(text)
  } catch {
    const textarea = document.createElement('textarea')
    textarea.value = text
    textarea.style.position = 'fixed'
    textarea.style.opacity = '0'
    document.body.appendChild(textarea)
    textarea.select()
    document.execCommand('copy')
    document.body.removeChild(textarea)
  }
  ElMessage.success(message)
}

function openDocs(path: string) {
  window.open(`${origin}${path}`, '_blank', 'noopener')
}
</script>

<style scoped lang="scss">
.oa-view {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 18px 20px;
}

.oa-head {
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

.access-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px 14px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-sm);
}

.access-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: var(--app-text-2);
}

.step-no {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 18px;
  height: 18px;
  font-size: 11px;
  font-weight: 600;
  color: var(--app-primary);
  background: var(--app-primary-softer);
  border-radius: 50%;
}

.access-label {
  color: var(--app-text-3);
}

.access-code {
  padding: 2px 8px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 11.5px;
  color: var(--app-text-1);
  background: var(--app-surface-soft);
  border-radius: 5px;
}

.oa-body {
  flex: 1;
  min-height: 240px;
}

.oa-group + .oa-group {
  margin-top: 14px;
}

.group-head {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 2px 6px;
}

.group-title {
  font-size: 12px;
  font-weight: 700;
  color: var(--app-text-2);
}

.group-count {
  padding: 0 6px;
  font-size: 10.5px;
  color: var(--app-text-3);
  background: var(--app-surface-soft);
  border-radius: 999px;
}

.ep-list {
  overflow: hidden;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-sm);
}

.ep-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 12px;
  font-size: 12px;
  border-bottom: 1px solid var(--app-border);
  transition: background-color 0.16s;

  &:last-child {
    border-bottom: none;
  }

  &:hover {
    background: var(--app-surface-hover);
  }
}

.method {
  flex-shrink: 0;
  width: 54px;
  padding: 2px 0;
  font-size: 10.5px;
  font-weight: 700;
  text-align: center;
  border-radius: 4px;

  &.get {
    color: #1f7a4d;
    background: rgba(34, 197, 94, 0.12);
  }

  &.post {
    color: #1c64b8;
    background: rgba(59, 130, 246, 0.14);
  }

  &.put,
  &.patch {
    color: #a15c0a;
    background: rgba(245, 158, 11, 0.16);
  }

  &.delete {
    color: #b42318;
    background: rgba(239, 68, 68, 0.13);
  }
}

.ep-path {
  flex: 0 0 268px;
  min-width: 0;
  overflow: hidden;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 11.5px;
  color: var(--app-text-1);
  white-space: nowrap;
  text-overflow: ellipsis;
}

.ep-summary {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  color: var(--app-text-2);
  white-space: nowrap;
  text-overflow: ellipsis;
}

.ep-badge {
  flex-shrink: 0;
  padding: 1px 7px;
  font-size: 10.5px;
  border-radius: 999px;

  &.is-auth {
    color: var(--app-primary);
    background: var(--app-primary-softer);
  }

  &.is-public {
    color: var(--app-text-3);
    background: var(--app-surface-soft);
  }
}

.ep-action {
  flex-shrink: 0;
  color: var(--app-text-3);
  cursor: pointer;
  transition: color 0.16s;

  &:hover {
    color: var(--app-primary);
  }
}
</style>
