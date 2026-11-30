<template>
  <div class="mcp-page">
    <div class="glass-card">
      <div class="page-header">
        <div class="header-left">
          <div class="header-icon">
            <el-icon :size="22"><Connection /></el-icon>
          </div>
          <div>
            <h2 class="page-title">MCP 客户端</h2>
            <p class="page-desc">
              配置 MCP 服务器，工具将以 mcp__&lt;server&gt;__&lt;tool&gt; 注入对话
            </p>
          </div>
        </div>
        <el-button type="primary" :icon="Plus" class="add-btn" @click="openDialog()">
          新增MCP客户端
        </el-button>
      </div>

      <el-table v-loading="loading" :data="servers" row-key="id" class="server-table">
        <el-table-column label="serverName" min-width="120">
          <template #default="{ row }">
            <div class="server-name">
              <span class="server-icon" :class="{ off: !row.enabled }">
                <el-icon :size="15"><Connection /></el-icon>
              </span>
              <span class="name-text">{{ row.name }}</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="传输方式" width="150" align="center" class-name="col-transport">
          <template #default="{ row }">
            <el-tag
              size="small"
              effect="light"
              round
              class="transport-tag"
              :type="row.transport === 'stdio' ? 'info' : 'primary'"
            >
              {{ row.transport }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="连接信息" min-width="220" class-name="col-conn">
          <template #default="{ row }">
            <div class="conn-chip" :title="connText(row)">
              <span class="mono conn-text"><template v-for="(part, i) in connParts(row)" :key="i">{{ part }}<wbr /></template></span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="工具" width="120" align="center">
          <template #default="{ row }">
            <span v-if="!row.enabled" class="tool-count disabled">未启用</span>
            <span v-else-if="toolState(row.id).loading && !toolState(row.id).loaded" class="tool-count loading">
              <el-icon class="is-loading"><Loading /></el-icon>探测中
            </span>
            <button
              v-else-if="toolState(row.id).error"
              class="tool-count error"
              :title="toolState(row.id).error || ''"
              @click="openToolsDialog(row)"
            >
              <el-icon><WarningFilled /></el-icon>连接失败
            </button>
            <button v-else class="tool-count ready" @click="openToolsDialog(row)">
              <el-icon><Tools /></el-icon>{{ toolState(row.id).tools.length }} 个工具
            </button>
          </template>
        </el-table-column>
        <el-table-column label="启用" width="64" align="center">
          <template #default="{ row }">
            <el-switch :model-value="row.enabled" @change="handleToggle(row.id)" />
          </template>
        </el-table-column>
        <el-table-column label="操作" width="96" align="center" fixed="right">
          <template #default="{ row }">
            <el-button size="small" link type="primary" @click="openDialog(row)">编辑</el-button>
            <el-button size="small" link type="danger" @click="handleDelete(row.id)">删除</el-button>
          </template>
        </el-table-column>
        <template #empty>
          <el-empty description="暂无 MCP 服务器，点击右上角新增" :image-size="80" />
        </template>
      </el-table>
    </div>

    <!-- 工具列表弹窗 -->
    <el-dialog v-model="toolsDialogVisible" width="720px" class="tools-dialog">
      <template #header>
        <div class="tools-dialog-header">
          <div class="tdh-icon">
            <el-icon :size="20"><Connection /></el-icon>
          </div>
          <div class="tdh-text">
            <div class="tdh-title">{{ toolsDialogServer?.name }} · 工具列表</div>
            <div class="tdh-sub">
              共 {{ dialogTools.length }} 个工具 · 以 mcp__{{ toolsDialogServer?.name }}__&lt;tool&gt; 注入
            </div>
          </div>
        </div>
      </template>

      <div class="tools-toolbar">
        <el-input
          v-model="toolKeyword"
          placeholder="搜索工具名 / 描述"
          clearable
          :prefix-icon="Search"
        />
        <el-button
          :icon="Refresh"
          circle
          :loading="dialogLoading"
          title="重新连接服务器获取工具"
          @click="refreshDialogTools"
        />
      </div>

      <el-alert
        v-if="dialogError"
        :title="`连接失败：${dialogError}`"
        type="error"
        show-icon
        :closable="false"
        class="tool-error"
      />

      <div v-loading="dialogLoading" class="tool-list">
        <template v-if="filteredTools.length">
          <div v-for="t in filteredTools" :key="t.full_name" class="tool-card">
            <div class="tool-card-head">
              <span class="tool-name">{{ t.name }}</span>
              <span class="tool-full mono">{{ t.full_name }}</span>
            </div>
            <p class="tool-desc">{{ t.description || '暂无描述' }}</p>
          </div>
        </template>
        <el-empty
          v-else-if="!dialogLoading && !dialogError"
          :description="toolKeyword ? '没有匹配的工具' : '该服务器暂无工具'"
          :image-size="70"
        />
      </div>
    </el-dialog>

    <!-- 新建 / 编辑 -->
    <el-dialog
      v-model="dialogVisible"
      :title="editingId ? '编辑 MCP 服务器' : '新增 MCP 服务器'"
      width="600px"
      class="edit-dialog"
    >
      <el-form :model="form" label-width="120px">
        <el-form-item label="serverName" required>
          <el-input v-model="form.name" placeholder="仅字母/数字/下划线/短横线，如 platform" />
        </el-form-item>
        <el-form-item label="传输方式" required>
          <el-radio-group v-model="form.transport">
            <el-radio-button label="stdio" />
            <el-radio-button label="streamable-http" />
          </el-radio-group>
        </el-form-item>

        <template v-if="form.transport === 'stdio'">
          <el-form-item label="command" required>
            <el-input v-model="form.command" placeholder="如 npx / uvx / python" />
          </el-form-item>
          <el-form-item label="args">
            <el-input
              v-model="argsText"
              type="textarea"
              :rows="3"
              placeholder='JSON 数组，如 ["-y","@modelcontextprotocol/server-filesystem","/data"]'
            />
          </el-form-item>
          <el-form-item label="env">
            <el-input
              v-model="envText"
              type="textarea"
              :rows="3"
              placeholder='JSON 对象，如 {"API_KEY":"xxx"}'
            />
          </el-form-item>
        </template>

        <template v-else>
          <el-form-item label="url" required>
            <el-input v-model="form.url" :placeholder="urlPlaceholder" />
          </el-form-item>
          <el-form-item label="headers">
            <el-input
              v-model="headersText"
              type="textarea"
              :rows="3"
              placeholder='JSON 对象，如 {"Authorization":"Bearer xxx"}'
            />
          </el-form-item>
        </template>

        <el-form-item label="调用超时(ms)">
          <el-input-number v-model="form.tool_call_timeout_ms" :min="1000" :step="1000" style="width: 100%" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="handleSave">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Connection, Loading, Plus, Refresh, Search, Tools, WarningFilled } from '@element-plus/icons-vue'
import {
  createMcpServer,
  deleteMcpServer,
  listMcpServers,
  listMcpServerTools,
  toggleMcpServer,
  updateMcpServer
} from '@/api/mcp'
import type { McpServer, McpTool } from '@/types'

interface McpForm {
  name: string
  transport: 'stdio' | 'streamable-http'
  command: string | null
  url: string | null
  tool_call_timeout_ms: number
}

interface ServerToolsState {
  loading: boolean
  loaded: boolean
  tools: McpTool[]
  error: string | null
}

// 模板属性值里直接写 "//" 会触发 vue-tsc 3.x 的 codegen bug，故放到脚本中
const urlPlaceholder = '如 http://localhost:8000/platform/mcp'

const servers = ref<McpServer[]>([])
const loading = ref(false)
const saving = ref(false)
const dialogVisible = ref(false)
const editingId = ref<string | null>(null)

// 每台服务器的工具探测结果（页面加载后并行拉取）
const serverTools = reactive<Record<string, ServerToolsState>>({})

// 工具弹窗
const toolsDialogVisible = ref(false)
const toolsDialogServerId = ref<string | null>(null)
const toolKeyword = ref('')

// JSON 文本域：便于编辑 args / env / headers（保存时校验）
const argsText = ref('')
const envText = ref('')
const headersText = ref('')

const form = reactive<McpForm>({
  name: '',
  transport: 'streamable-http',
  command: null,
  url: null,
  tool_call_timeout_ms: 60000
})

const EMPTY_STATE: ServerToolsState = { loading: false, loaded: false, tools: [], error: null }

function toolState(id: string): ServerToolsState {
  return serverTools[id] ?? EMPTY_STATE
}

/** 表格展示用连接串：stdio 为命令 + 参数，HTTP 为 url */
function connText(row: McpServer): string {
  if (row.transport === 'stdio') {
    return `${row.command ?? ''} ${(row.args || []).join(' ')}`.trim()
  }
  return row.url ?? ''
}

/** 按 "/" 切分连接串，配合 <wbr> 让长 URL 在路径分隔处换行 */
function connParts(row: McpServer): string[] {
  const parts = connText(row).split('/')
  return parts.map((part, i) => (i < parts.length - 1 ? `${part}/` : part))
}

/** 实时连接单台服务器拉取工具列表；失败原因写入 error，不抛异常 */
async function fetchServerTools(serverId: string) {
  const server = servers.value.find((s) => s.id === serverId)
  if (!server) return
  if (!server.enabled) {
    serverTools[serverId] = { ...EMPTY_STATE, loaded: true }
    return
  }
  serverTools[serverId] = {
    loading: true,
    loaded: toolState(serverId).loaded,
    tools: toolState(serverId).tools,
    error: null
  }
  try {
    const res = await listMcpServerTools(serverId)
    serverTools[serverId] = { loading: false, loaded: true, tools: res.data.tools, error: res.data.error }
  } catch (err: any) {
    serverTools[serverId] = {
      loading: false,
      loaded: true,
      tools: [],
      error: err?.message ?? '连接失败'
    }
  }
}

function loadAllTools() {
  for (const s of servers.value) fetchServerTools(s.id)
}

async function loadServers() {
  loading.value = true
  try {
    const res = await listMcpServers()
    servers.value = res.data
    loadAllTools()
  } finally {
    loading.value = false
  }
}

const toolsDialogServer = computed(
  () => servers.value.find((s) => s.id === toolsDialogServerId.value) ?? null
)
const dialogLoading = computed(() =>
  toolsDialogServerId.value ? toolState(toolsDialogServerId.value).loading : false
)
const dialogError = computed(() =>
  toolsDialogServerId.value ? toolState(toolsDialogServerId.value).error : null
)
const dialogTools = computed(() =>
  toolsDialogServerId.value ? toolState(toolsDialogServerId.value).tools : []
)
const filteredTools = computed(() => {
  const kw = toolKeyword.value.trim().toLowerCase()
  if (!kw) return dialogTools.value
  return dialogTools.value.filter(
    (t) =>
      t.name.toLowerCase().includes(kw) ||
      (t.description || '').toLowerCase().includes(kw) ||
      t.full_name.toLowerCase().includes(kw)
  )
})

function openToolsDialog(row: McpServer) {
  toolsDialogServerId.value = row.id
  toolKeyword.value = ''
  toolsDialogVisible.value = true
  const st = toolState(row.id)
  if (!st.loaded && !st.loading) fetchServerTools(row.id)
}

function refreshDialogTools() {
  if (toolsDialogServerId.value) fetchServerTools(toolsDialogServerId.value)
}

function openDialog(row?: McpServer) {
  editingId.value = row?.id ?? null
  Object.assign(form, {
    name: row?.name ?? '',
    transport: row?.transport ?? 'streamable-http',
    command: row?.command ?? null,
    url: row?.url ?? null,
    tool_call_timeout_ms: row?.tool_call_timeout_ms ?? 60000
  })
  argsText.value = row?.args ? JSON.stringify(row.args) : ''
  envText.value = row?.env ? JSON.stringify(row.env) : ''
  headersText.value = row?.headers ? JSON.stringify(row.headers) : ''
  dialogVisible.value = true
}

/** 安全解析 JSON 文本域，空值返回 null */
function parseJson<T>(text: string, label: string): T | null {
  if (!text.trim()) return null
  try {
    return JSON.parse(text) as T
  } catch {
    throw new Error(`${label} 不是合法 JSON`)
  }
}

async function handleSave() {
  if (!form.name.trim()) {
    ElMessage.warning('serverName 不能为空')
    return
  }
  let payload: Record<string, any>
  try {
    payload = {
      ...form,
      args: form.transport === 'stdio' ? parseJson<string[]>(argsText.value, 'args') : null,
      env: form.transport === 'stdio' ? parseJson<Record<string, string>>(envText.value, 'env') : null,
      headers:
        form.transport === 'streamable-http'
          ? parseJson<Record<string, string>>(headersText.value, 'headers')
          : null
    }
  } catch (err: any) {
    ElMessage.error(err.message)
    return
  }
  if (form.transport === 'stdio' && !form.command) {
    ElMessage.warning('stdio 传输必须填写 command')
    return
  }
  if (form.transport === 'streamable-http' && !form.url) {
    ElMessage.warning('streamable-http 传输必须填写 url')
    return
  }

  saving.value = true
  try {
    if (editingId.value) {
      await updateMcpServer(editingId.value, payload)
    } else {
      await createMcpServer(payload)
    }
    ElMessage.success('保存成功，patch 已更新（下一次对话生效）')
    dialogVisible.value = false
    await loadServers()
  } finally {
    saving.value = false
  }
}

async function handleToggle(id: string) {
  await toggleMcpServer(id)
  await loadServers()
}

async function handleDelete(id: string) {
  await ElMessageBox.confirm('确定删除该 MCP 服务器？', '提示', { type: 'warning' })
  await deleteMcpServer(id)
  ElMessage.success('已删除')
  await loadServers()
}

onMounted(loadServers)
</script>

<style scoped lang="scss">
.mcp-page {
  min-height: 100%;
  padding: 20px;
  background: linear-gradient(135deg, #f8fafc 0%, #f0f9ff 50%, #faf5ff 100%);
}

.glass-card {
  background: rgb(255 255 255 / 88%);
  backdrop-filter: blur(12px);
  border: 1px solid rgb(148 163 184 / 15%);
  border-radius: 16px;
  box-shadow: 0 4px 24px rgb(15 23 42 / 5%);
  padding: 20px 24px;
}

.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 18px;

  .header-left {
    display: flex;
    align-items: center;
    gap: 12px;
  }

  .header-icon {
    width: 42px;
    height: 42px;
    border-radius: 12px;
    background: linear-gradient(135deg, #5d87ff 0%, #7c5cfc 100%);
    display: flex;
    align-items: center;
    justify-content: center;
    color: #fff;
    box-shadow: 0 4px 12px rgb(93 135 255 / 30%);
  }

  .page-title {
    margin: 0;
    font-size: 18px;
    font-weight: 600;
    color: #1e293b;
  }

  .page-desc {
    margin: 4px 0 0;
    font-size: 12px;
    color: #64748b;
  }
}

.add-btn {
  border: none;
  background: linear-gradient(135deg, #5d87ff 0%, #7c5cfc 100%);
  box-shadow: 0 4px 12px rgb(93 135 255 / 30%);
  transition: all 0.2s;

  &:hover,
  &:focus {
    background: linear-gradient(135deg, #4f77f0 0%, #6d4df0 100%);
    transform: translateY(-1px);
    box-shadow: 0 6px 16px rgb(93 135 255 / 40%);
  }
}

.server-table {
  border-radius: 12px;
  overflow: hidden;

  :deep(.el-table__inner-wrapper) {
    border-radius: 12px;
  }

  :deep(th.el-table__cell) {
    background: rgb(248 250 252 / 90%);
    color: #475569;
    font-weight: 600;
  }

  :deep(.el-table__row) {
    transition: background 0.2s;
  }

  :deep(.el-table__row:hover > td) {
    background: rgb(93 135 255 / 5%) !important;
  }

  :deep(.el-table__body .el-table__cell) {
    padding: 13px 0;
  }

  :deep(.col-transport .cell) {
    padding: 0 12px;
  }

  :deep(.col-conn .cell) {
    padding: 0 18px;
  }
}

.server-name {
  display: flex;
  align-items: center;
  gap: 10px;

  .server-icon {
    width: 30px;
    height: 30px;
    border-radius: 8px;
    background: linear-gradient(135deg, rgb(93 135 255 / 15%), rgb(124 92 252 / 15%));
    color: #5d87ff;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;

    &.off {
      background: #f1f5f9;
      color: #94a3b8;
    }
  }

  .name-text {
    font-weight: 600;
    color: #1e293b;
  }
}

.mono {
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 12px;
  color: #64748b;
}

.transport-tag {
  height: 22px;
  padding: 0 8px;
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 10.5px;
  letter-spacing: 0.01em;
}

.conn-chip {
  display: flex;
  align-items: flex-start;
  max-width: 100%;
  padding: 5px 9px;
  background: rgb(248 250 252 / 90%);
  border: 1px solid rgb(148 163 184 / 16%);
  border-radius: 7px;
}

.conn-text {
  display: block;
  overflow-wrap: anywhere;
  color: #475569;
  line-height: 1.45;
  white-space: normal;
  word-break: normal;
}

.tool-count {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 10px;
  border-radius: 999px;
  font-size: 12px;
  white-space: nowrap;
  border: none;
  background: none;
  cursor: default;
  font-family: inherit;

  &.disabled {
    background: #f1f5f9;
    color: #94a3b8;
  }

  &.loading {
    background: rgb(93 135 255 / 8%);
    color: #5d87ff;
  }

  &.error {
    background: rgb(245 108 108 / 10%);
    color: #f56c6c;
    cursor: pointer;
    transition: all 0.2s;

    &:hover {
      background: rgb(245 108 108 / 18%);
    }
  }

  &.ready {
    background: rgb(93 135 255 / 10%);
    color: #4f46e5;
    cursor: pointer;
    transition: all 0.2s;

    &:hover {
      background: rgb(93 135 255 / 18%);
      transform: translateY(-1px);
      box-shadow: 0 2px 8px rgb(93 135 255 / 20%);
    }
  }
}
</style>

<style lang="scss">
/* el-dialog 内容 teleport 到 body，需非 scoped 样式 */
.tools-dialog {
  border-radius: 16px;
  overflow: hidden;

  .el-dialog__header {
    padding: 18px 24px 14px;
    margin-right: 0;
    border-bottom: 1px solid rgb(148 163 184 / 12%);
  }

  .el-dialog__body {
    padding: 16px 24px 24px;
  }

  .tools-dialog-header {
    display: flex;
    align-items: center;
    gap: 12px;

    .tdh-icon {
      width: 38px;
      height: 38px;
      border-radius: 10px;
      background: linear-gradient(135deg, #5d87ff 0%, #7c5cfc 100%);
      display: flex;
      align-items: center;
      justify-content: center;
      color: #fff;
      flex-shrink: 0;
    }

    .tdh-title {
      font-size: 15px;
      font-weight: 600;
      color: #1e293b;
    }

    .tdh-sub {
      font-size: 12px;
      color: #94a3b8;
      margin-top: 2px;
    }
  }

  .tools-toolbar {
    display: flex;
    gap: 10px;
    margin-bottom: 12px;
  }

  .tool-error {
    margin-bottom: 12px;
    border-radius: 8px;
  }

  .tool-list {
    display: grid;
    gap: 10px;
    max-height: 52vh;
    overflow-y: auto;
    padding-right: 4px;
    min-height: 120px;
  }

  .tool-card {
    border: 1px solid rgb(148 163 184 / 18%);
    border-radius: 12px;
    padding: 12px 14px;
    background: rgb(248 250 252 / 60%);
    transition: all 0.2s;

    &:hover {
      border-color: #5d87ff;
      box-shadow: 0 4px 12px rgb(93 135 255 / 12%);
      transform: translateY(-1px);
    }
  }

  .tool-card-head {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
  }

  .tool-name {
    font-weight: 600;
    color: #1e293b;
    font-size: 13px;
  }

  .tool-full {
    font-size: 11px;
    color: #5d87ff;
    background: rgb(93 135 255 / 8%);
    padding: 2px 8px;
    border-radius: 10px;
    font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  }

  .tool-desc {
    margin: 6px 0 0;
    font-size: 12px;
    color: #64748b;
    line-height: 1.6;
  }
}

.edit-dialog {
  border-radius: 16px;
  overflow: hidden;
}
</style>
