<template>
  <div class="third-party-kb">
    <section class="tp-head">
      <div class="tp-head-text">
        <h3>第三方知识库</h3>
        <p>
          连接 RAGFlow / Dify / WeKnora，一个连接对应一个外部知识库；
          添加后可在「Agent 预设」中绑定，让 Agent 检索该库内容。
        </p>
      </div>
      <el-button type="primary" :icon="Plus" @click="openCreate">添加第三方知识库</el-button>
    </section>

    <div v-loading="loading" class="tp-body">
      <div v-if="items.length" class="tp-grid">
        <article
          v-for="item in items"
          :key="item.id"
          class="tp-card"
          :class="{ 'is-off': !item.enabled }"
        >
          <header class="tp-card-head">
            <span class="tp-badge" :class="`tp-badge--${item.provider}`">
              <el-icon :size="18"><component :is="providerIcon(item.provider)" /></el-icon>
            </span>
            <div class="tp-title">
              <strong :title="item.name">{{ item.name }}</strong>
              <small>{{ item.provider_label }} · {{ item.dataset_name || '未选择知识库' }}</small>
            </div>
            <span class="tp-status" :class="item.enabled ? 'is-on' : 'is-off'">
              {{ item.enabled ? '已启用' : '已停用' }}
            </span>
          </header>

          <dl class="tp-meta">
            <div>
              <dt>服务地址</dt>
              <dd :title="item.base_url">{{ item.base_url || '—' }}</dd>
            </div>
            <div>
              <dt>数据集</dt>
              <dd :title="item.dataset_name || item.dataset_id">
                {{ item.dataset_name || item.dataset_id || '—' }}
              </dd>
            </div>
            <div>
              <dt>检索参数</dt>
              <dd>Top K {{ item.top_k }} · 阈值 {{ item.score_threshold }} · {{ item.timeout_s }}s</dd>
            </div>
          </dl>

          <footer class="tp-card-foot">
            <el-switch
              :model-value="item.enabled"
              size="small"
              :loading="togglingId === item.id"
              @change="(value: boolean) => toggleEnabled(item, value)"
            />
            <span class="tp-switch-label">{{ item.enabled ? '允许 Agent 检索' : '已停用检索' }}</span>
            <div class="tp-actions">
              <el-button text :icon="Edit" @click="openEdit(item)">编辑</el-button>
              <el-button text type="danger" :icon="Delete" @click="remove(item)">删除</el-button>
            </div>
          </footer>
        </article>
      </div>

      <section v-else-if="!loading" class="tp-empty">
        <div class="tp-empty-icon">
          <el-icon :size="28"><Connection /></el-icon>
        </div>
        <strong>还没有第三方知识库</strong>
        <p>
          点击「添加第三方知识库」，填写服务地址与 API Key，平台会自动识别服务商并拉取知识库；
          保存后即可在 Agent 预设中绑定。
        </p>
        <el-button type="primary" :icon="Plus" @click="openCreate">添加第三方知识库</el-button>
      </section>
    </div>

    <el-dialog
      v-model="dialogVisible"
      :title="editingId ? '编辑第三方知识库' : '添加第三方知识库'"
      width="760px"
      destroy-on-close
      @closed="resetForm"
    >
      <el-form :model="kbDraft" label-position="top" class="tp-form">
        <el-form-item label="名称（可选）">
          <el-input
            v-model="kbDraft.name"
            maxlength="128"
            placeholder="例如：运维知识库；留空则使用数据集名称"
          />
        </el-form-item>

        <el-form-item label="服务地址（Base URL）" required>
          <el-input
            v-model="kbDraft.base_url"
            clearable
            :placeholder="currentMeta?.base_url_hint || 'http://host 或完整的 API 地址'"
          />
          <div class="tp-field-tip">
            RAGFlow 不带 <code>/api</code> 前缀；Dify 以 <code>/v1</code> 结尾；WeKnora 也支持 MCP 端点
            <code>http://host/mcp/&lt;id&gt;</code>。
          </div>
        </el-form-item>

        <el-form-item label="API Key" required>
          <el-input
            v-model="kbDraft.api_key"
            :type="keyVisible ? 'text' : 'password'"
            :placeholder="keyPlaceholder"
          >
            <template #suffix>
              <el-icon
                class="tp-key-toggle"
                :class="{ 'is-busy': revealing }"
                @click="toggleKeyVisible"
              >
                <Hide v-if="keyVisible" />
                <View v-else />
              </el-icon>
            </template>
          </el-input>
          <div class="tp-field-tip">
            密钥仅保存在服务端，读取时只显示掩码；点击右侧图标可查看已保存密钥，留空表示不修改。
          </div>
        </el-form-item>

        <el-form-item label="知识库" required>
          <div class="tp-dataset-row">
            <el-select
              v-model="kbDraft.dataset_id"
              filterable
              :loading="fetching"
              placeholder="先填写连接信息并拉取列表"
              style="flex: 1"
              @change="onDatasetChange"
            >
              <el-option
                v-for="item in datasets"
                :key="item.id"
                :label="item.name"
                :value="item.id"
              />
            </el-select>
            <el-button :icon="Refresh" :loading="fetching" @click="fetchDatasets">
              拉取列表
              <span v-if="datasets.length" class="tp-dataset-count">（{{ datasets.length }}）</span>
            </el-button>
          </div>
          <div class="tp-field-tip" v-if="!datasets.length">
            填写连接信息后点击「拉取列表」，平台会自动识别服务商并展示可绑定的知识库。
          </div>
        </el-form-item>

        <button type="button" class="tp-advanced-toggle" @click="showAdvanced = !showAdvanced">
          <el-icon :size="13" :class="{ 'is-open': showAdvanced }"><ArrowDown /></el-icon>
          高级设置：服务商与检索参数
        </button>

        <div v-if="showAdvanced" class="tp-advanced">
          <el-form-item label="服务商">
            <el-select v-model="kbDraft.provider" style="width: 100%" @change="onProviderChange">
              <el-option
                v-for="item in providers"
                :key="item.provider"
                :label="item.label"
                :value="item.provider"
              />
            </el-select>
          </el-form-item>
          <div class="tp-form-grid tp-form-grid--3">
            <el-form-item label="Top K">
              <el-input-number v-model="kbDraft.top_k" :min="1" :max="20" style="width: 100%" />
            </el-form-item>
            <el-form-item label="相似度阈值">
              <el-input-number
                v-model="kbDraft.score_threshold"
                :min="0"
                :max="1"
                :step="0.05"
                style="width: 100%"
              />
            </el-form-item>
            <el-form-item label="超时（秒）">
              <el-input-number v-model="kbDraft.timeout_s" :min="5" :max="120" style="width: 100%" />
            </el-form-item>
          </div>
        </div>

        <el-form-item label="状态">
          <el-switch v-model="kbDraft.enabled" />
          <span class="tp-switch-label">启用后 Agent 才能检索该知识库</span>
        </el-form-item>
      </el-form>

      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import type { Component } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  ArrowDown,
  Connection,
  Cpu,
  DataAnalysis,
  Delete,
  Edit,
  Files,
  Hide,
  InfoFilled,
  MagicStick,
  Plus,
  Refresh,
  View
} from '@element-plus/icons-vue'
import {
  createThirdPartyKnowledgeBase,
  deleteThirdPartyKnowledgeBase,
  fetchKnowledgeBaseDatasets,
  listKnowledgeBaseProviders,
  listThirdPartyKnowledgeBases,
  revealThirdPartyKnowledgeBaseKey,
  updateThirdPartyKnowledgeBase
} from '@/api/knowledgeBase'
import type {
  KnowledgeBaseDataset,
  KnowledgeBaseProvider,
  KnowledgeBaseProviderMeta,
  ThirdPartyKnowledgeBase
} from '@/types'

const PROVIDER_ICONS: Record<KnowledgeBaseProvider, Component> = {
  auto: MagicStick,
  ragflow: DataAnalysis,
  dify: Cpu,
  weknora: Files
}

function providerIcon(provider: KnowledgeBaseProvider): Component {
  return PROVIDER_ICONS[provider] || MagicStick
}

const items = ref<ThirdPartyKnowledgeBase[]>([])
const providers = ref<KnowledgeBaseProviderMeta[]>([])
const datasets = ref<KnowledgeBaseDataset[]>([])
const loading = ref(false)
const saving = ref(false)
const fetching = ref(false)
const togglingId = ref('')
const dialogVisible = ref(false)
const editingId = ref<string | null>(null)
const showAdvanced = ref(false)
const keyVisible = ref(false)
const revealing = ref(false)

interface KbDraft {
  name: string
  enabled: boolean
  provider: KnowledgeBaseProvider
  base_url: string
  api_key: string
  has_api_key: boolean
  dataset_id: string
  dataset_name: string
  top_k: number
  score_threshold: number
  timeout_s: number
}

// 使用 ref（而非 reactive）承载表单，模板中的 v-model 会自动解包 value
const kbDraft = ref<KbDraft>({
  name: '',
  enabled: true,
  provider: 'auto' as KnowledgeBaseProvider,
  base_url: '',
  api_key: '',
  has_api_key: false,
  dataset_id: '',
  dataset_name: '',
  top_k: 5,
  score_threshold: 0,
  timeout_s: 20
})

const currentMeta = computed(() =>
  providers.value.find((item) => item.provider === kbDraft.value.provider)
)

const keyPlaceholder = computed(() => {
  if (kbDraft.value.has_api_key) {
    return `已保存：${kbDraft.value.api_key || '****'}（留空表示不修改，点右侧图标查看）`
  }
  return currentMeta.value?.api_key_hint || '填写 API Key'
})

onMounted(async () => {
  await Promise.all([loadProviders(), loadItems()])
})

async function loadProviders() {
  try {
    const res = await listKnowledgeBaseProviders()
    providers.value = res.data
  } catch {
    providers.value = []
  }
}

async function loadItems() {
  loading.value = true
  try {
    const res = await listThirdPartyKnowledgeBases()
    items.value = res.data
  } catch {
    items.value = []
  } finally {
    loading.value = false
  }
}

function resetForm() {
  editingId.value = null
  showAdvanced.value = false
  datasets.value = []
  keyVisible.value = false
  revealing.value = false
  Object.assign(kbDraft.value, {
    name: '',
    enabled: true,
    provider: 'auto',
    base_url: '',
    api_key: '',
    has_api_key: false,
    dataset_id: '',
    dataset_name: '',
    top_k: 5,
    score_threshold: 0,
    timeout_s: 20
  })
}

function openCreate() {
  resetForm()
  dialogVisible.value = true
}

function openEdit(item: ThirdPartyKnowledgeBase) {
  resetForm()
  editingId.value = item.id
  showAdvanced.value = item.provider !== 'auto'
  datasets.value = item.dataset_id
    ? [
        {
          id: item.dataset_id,
          name: item.dataset_name || item.dataset_id,
          document_count: 0,
          chunk_count: 0,
          description: ''
        }
      ]
    : []
  Object.assign(kbDraft.value, {
    name: item.name,
    enabled: item.enabled,
    provider: item.provider,
    base_url: item.base_url,
    api_key: '',
    has_api_key: item.has_api_key,
    dataset_id: item.dataset_id,
    dataset_name: item.dataset_name,
    top_k: item.top_k,
    score_threshold: item.score_threshold,
    timeout_s: item.timeout_s
  })
  dialogVisible.value = true
}

function onProviderChange() {
  kbDraft.value.dataset_id = ''
  kbDraft.value.dataset_name = ''
  datasets.value = []
}

/** 切换密钥明文：编辑态首次查看时按需向后端取明文，隐藏时清空输入回到「留空不修改」。 */
async function toggleKeyVisible() {
  if (!editingId.value || !kbDraft.value.has_api_key) {
    keyVisible.value = !keyVisible.value
    return
  }
  if (keyVisible.value) {
    keyVisible.value = false
    kbDraft.value.api_key = ''
    return
  }
  if (kbDraft.value.api_key) {
    keyVisible.value = true
    return
  }
  revealing.value = true
  try {
    const res = await revealThirdPartyKnowledgeBaseKey(editingId.value)
    kbDraft.value.api_key = res.data.api_key
    keyVisible.value = true
  } catch {
    ElMessage.error('获取已保存密钥失败，请重试')
  } finally {
    revealing.value = false
  }
}

function onDatasetChange(value: string) {
  const matched = datasets.value.find((item) => item.id === value)
  kbDraft.value.dataset_name = matched?.name || ''
}

function validateConnection(): boolean {
  if (!kbDraft.value.base_url.trim()) {
    ElMessage.warning('请先填写服务地址（Base URL）')
    return false
  }
  if (!kbDraft.value.api_key.trim() && !kbDraft.value.has_api_key) {
    ElMessage.warning('请先填写 API Key')
    return false
  }
  return true
}

async function fetchDatasets() {
  if (!validateConnection()) return
  fetching.value = true
  try {
    const res = await fetchKnowledgeBaseDatasets({
      provider: kbDraft.value.provider,
      base_url: kbDraft.value.base_url.trim(),
      api_key: kbDraft.value.api_key.trim(),
      timeout_s: kbDraft.value.timeout_s
    })
    // 自动识别成功后回填具体服务商，保存后检索无需重复探测
    if (res.data.provider && res.data.provider !== 'auto') {
      kbDraft.value.provider = res.data.provider as KnowledgeBaseProvider
      showAdvanced.value = true
    }
    datasets.value = res.data.datasets
    const matched = datasets.value.find((item) => item.id === kbDraft.value.dataset_id)
    if (matched) {
      kbDraft.value.dataset_name = matched.name
    } else if (datasets.value.length) {
      kbDraft.value.dataset_id = datasets.value[0].id
      kbDraft.value.dataset_name = datasets.value[0].name
    }
    if (!datasets.value.length) {
      ElMessage.warning('未拉取到知识库，请检查 API Key 权限')
    } else {
      ElMessage.success(
        `已识别 ${res.data.provider_label || '知识库'}，拉取到 ${datasets.value.length} 个知识库`
      )
    }
  } catch {
    /* 错误已由请求拦截器提示 */
  } finally {
    fetching.value = false
  }
}

function validateForm(): boolean {
  if (!kbDraft.value.base_url.trim()) {
    ElMessage.warning('请填写服务地址（Base URL）')
    return false
  }
  if (!kbDraft.value.api_key.trim() && !kbDraft.value.has_api_key) {
    ElMessage.warning('请填写 API Key')
    return false
  }
  if (!kbDraft.value.dataset_id.trim()) {
    ElMessage.warning('请选择要连接的知识库')
    return false
  }
  return true
}

async function save() {
  if (!validateForm()) return
  saving.value = true
  const payload = {
    name: kbDraft.value.name.trim(),
    enabled: kbDraft.value.enabled,
    provider: kbDraft.value.provider,
    base_url: kbDraft.value.base_url.trim(),
    api_key: kbDraft.value.api_key.trim(),
    dataset_id: kbDraft.value.dataset_id,
    dataset_name: kbDraft.value.dataset_name,
    top_k: kbDraft.value.top_k,
    score_threshold: kbDraft.value.score_threshold,
    timeout_s: kbDraft.value.timeout_s
  }
  try {
    if (editingId.value) {
      await updateThirdPartyKnowledgeBase(editingId.value, payload)
      ElMessage.success('已更新第三方知识库')
    } else {
      await createThirdPartyKnowledgeBase(payload)
      ElMessage.success('已添加第三方知识库')
    }
    dialogVisible.value = false
    await loadItems()
  } catch {
    /* 错误已由请求拦截器提示 */
  } finally {
    saving.value = false
  }
}

async function toggleEnabled(item: ThirdPartyKnowledgeBase, value: boolean) {
  togglingId.value = item.id
  try {
    await updateThirdPartyKnowledgeBase(item.id, {
      name: item.name,
      enabled: value,
      provider: item.provider,
      base_url: item.base_url,
      // 空字符串表示沿用已保存密钥
      api_key: '',
      dataset_id: item.dataset_id,
      dataset_name: item.dataset_name,
      top_k: item.top_k,
      score_threshold: item.score_threshold,
      timeout_s: item.timeout_s
    })
    item.enabled = value
    ElMessage.success(value ? '已启用' : '已停用')
  } catch {
    /* 错误已由请求拦截器提示 */
  } finally {
    togglingId.value = ''
  }
}

async function remove(item: ThirdPartyKnowledgeBase) {
  try {
    await ElMessageBox.confirm(
      `删除后，绑定该知识库的 Agent 预设会自动解绑。确定删除「${item.name}」吗？`,
      '删除第三方知识库',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  try {
    await deleteThirdPartyKnowledgeBase(item.id)
    ElMessage.success('已删除')
    await loadItems()
  } catch {
    /* 错误已由请求拦截器提示 */
  }
}
</script>

<style scoped>
.third-party-kb {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.tp-head {
  display: flex;
  gap: 16px;
  align-items: flex-start;
  justify-content: space-between;
  padding: 20px 22px;
  background:
    radial-gradient(120% 180% at 100% 0%, rgb(93 135 255 / 10%) 0%, transparent 62%),
    var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-lg);
  box-shadow: var(--app-shadow-sm);
}

.tp-head-text {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
}

.tp-head-text h3 {
  margin: 0;
  font-size: 16px;
  font-weight: 700;
  color: var(--app-text-1);
}

.tp-head-text p {
  max-width: 640px;
  margin: 0;
  font-size: 12px;
  line-height: 1.7;
  color: var(--app-text-3);
}

.tp-body {
  min-height: 200px;
}

.tp-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(340px, 1fr));
  gap: 16px;
}

.tp-card {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 18px 20px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-lg);
  box-shadow: var(--app-shadow-sm);
  transition: border-color 0.2s, box-shadow 0.2s, transform 0.2s;
}

.tp-card:hover {
  border-color: var(--app-primary);
  box-shadow: 0 10px 24px rgb(93 135 255 / 12%);
  transform: translateY(-1px);
}

.tp-card.is-off {
  opacity: 0.72;
}

.tp-card-head {
  display: flex;
  gap: 12px;
  align-items: center;
}

.tp-badge {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 40px;
  height: 40px;
  color: #fff;
  background: linear-gradient(135deg, #5d87ff 0%, #7f9dff 100%);
  border-radius: 12px;
  box-shadow: 0 6px 16px rgb(93 135 255 / 26%);
}

.tp-badge--ragflow {
  background: linear-gradient(135deg, #6f5bff 0%, #9b8bff 100%);
}

.tp-badge--dify {
  background: linear-gradient(135deg, #16b8a6 0%, #4ad7c3 100%);
}

.tp-badge--weknora {
  background: linear-gradient(135deg, #3d7eff 0%, #62b0ff 100%);
}

.tp-title {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.tp-title strong {
  overflow: hidden;
  font-size: 14px;
  font-weight: 700;
  color: var(--app-text-1);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.tp-title small {
  overflow: hidden;
  font-size: 11.5px;
  color: var(--app-text-3);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.tp-status {
  flex-shrink: 0;
  padding: 3px 9px;
  font-size: 11px;
  font-weight: 600;
  border-radius: 999px;
}

.tp-status.is-on {
  color: #0f9d70;
  background: rgb(15 157 112 / 10%);
}

.tp-status.is-off {
  color: var(--app-text-3);
  background: var(--app-fill);
}

.tp-meta {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin: 0;
}

.tp-meta > div {
  display: flex;
  gap: 10px;
  align-items: baseline;
  min-width: 0;
}

.tp-meta dt {
  flex-shrink: 0;
  width: 64px;
  font-size: 11.5px;
  color: var(--app-text-3);
}

.tp-meta dd {
  flex: 1;
  margin: 0;
  overflow: hidden;
  font-size: 12px;
  color: var(--app-text-2);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.tp-card-foot {
  display: flex;
  gap: 8px;
  align-items: center;
  padding-top: 12px;
  border-top: 1px dashed var(--app-border);
}

.tp-switch-label {
  margin-left: 4px;
  font-size: 11.5px;
  color: var(--app-text-3);
}

.tp-actions {
  display: inline-flex;
  gap: 2px;
  margin-left: auto;
}

.tp-empty {
  display: flex;
  flex-direction: column;
  gap: 12px;
  align-items: center;
  padding: 48px 24px;
  text-align: center;
  background:
    radial-gradient(90% 140% at 50% 0%, rgb(93 135 255 / 10%) 0%, transparent 60%),
    var(--app-surface);
  border: 1px dashed var(--app-border-strong);
  border-radius: var(--app-radius-lg);
}

.tp-empty-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 60px;
  height: 60px;
  color: #fff;
  background: linear-gradient(135deg, #5d87ff 0%, #7f9dff 100%);
  border-radius: 18px;
  box-shadow: 0 10px 24px rgb(93 135 255 / 28%);
}

.tp-empty strong {
  font-size: 15px;
  color: var(--app-text-1);
}

.tp-empty p {
  max-width: 480px;
  margin: 0;
  font-size: 12px;
  line-height: 1.7;
  color: var(--app-text-3);
}

.tp-form-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 14px;
}

.tp-form-grid--3 {
  grid-template-columns: repeat(3, 1fr);
}

.tp-field-tip {
  margin-top: 6px;
  font-size: 11.5px;
  line-height: 1.6;
  color: var(--app-text-3);
}

.tp-field-tip code {
  padding: 1px 5px;
  margin: 0 2px;
  font-size: 11px;
  font-family: "JetBrains Mono", ui-monospace, "Cascadia Code", Consolas, monospace;
  color: var(--app-text-2);
  background: var(--app-fill);
  border: 1px solid var(--app-border);
  border-radius: 4px;
}

.tp-dataset-row {
  display: flex;
  gap: 8px;
  align-items: center;
}

.tp-key-toggle {
  cursor: pointer;
  color: var(--app-text-3);
  transition: color 0.15s ease;
}

.tp-key-toggle:hover {
  color: var(--app-accent, #3b82f6);
}

.tp-key-toggle.is-busy {
  cursor: progress;
  opacity: 0.5;
}

.tp-dataset-count {
  margin-left: 2px;
  opacity: 0.7;
}

.tp-advanced-toggle {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  padding: 0;
  margin-bottom: 14px;
  font-size: 12px;
  color: var(--app-text-2);
  cursor: pointer;
  background: none;
  border: none;
}

.tp-advanced-toggle .is-open {
  transform: rotate(180deg);
}

.tp-advanced {
  padding: 14px 16px 0;
  margin-bottom: 14px;
  background: var(--app-fill);
  border-radius: 12px;
}

@media (max-width: 720px) {
  .tp-head {
    flex-direction: column;
    align-items: stretch;
  }

  .tp-grid {
    grid-template-columns: 1fr;
  }

  .tp-form-grid,
  .tp-form-grid--3 {
    grid-template-columns: 1fr;
  }
}
</style>
