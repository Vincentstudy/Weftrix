<template>
  <div class="page-container">
    <div class="page-card">
      <div class="page-header">
        <div>
          <h2 class="page-title">模型配置</h2>
          <p class="page-desc">配置 provider / model / 推理强度，支持连接测试与设为默认</p>
        </div>
        <el-button type="primary" :icon="Plus" @click="openDialog()">新建配置</el-button>
      </div>

      <section class="provider-hub">
        <div class="hub-head">
          <span class="hub-icon"><el-icon :size="18"><MagicStick /></el-icon></span>
          <div class="hub-head-text">
            <h3>第三方模型厂商接入</h3>
            <p>选择模型厂商并粘贴该厂商的 API Key，即可完成接入</p>
          </div>
          <span class="hub-badge">OpenAI 兼容</span>
        </div>

        <div class="hub-form">
          <div class="hub-row">
            <el-select
              v-model="hubProvider"
              class="hub-provider"
              size="large"
              placeholder="选择厂商"
              @change="handleProviderChange"
            >
              <el-option
                v-for="p in providers"
                :key="p.provider"
                :label="p.label"
                :value="p.provider"
              />
            </el-select>
            <el-input
              v-model="hubKey"
              class="hub-grow"
              type="password"
              show-password
              clearable
              size="large"
              placeholder="粘贴该厂商的 API Key"
              @keyup.enter="handleConnect"
            >
              <template #prefix>
                <el-icon><Key /></el-icon>
              </template>
            </el-input>
          </div>
          <div class="hub-row">
            <el-select
              v-model="hubModel"
              class="hub-grow"
              filterable
              allow-create
              default-first-option
              size="large"
              placeholder="选择或输入模型名"
            >
              <el-option v-for="m in hubModels" :key="m" :label="m" :value="m" />
            </el-select>
            <el-button
              type="primary"
              size="large"
              :loading="connecting"
              :disabled="!hubProvider || !hubModel"
              @click="handleConnect"
            >
              接入并启用
            </el-button>
          </div>
          <p v-if="hubBaseUrl" class="hub-base-tip">接口地址：{{ hubBaseUrl }}</p>
        </div>
      </section>

      <el-table v-loading="loading" :data="models" row-key="id" stripe>
        <el-table-column prop="name" label="名称" min-width="140">
          <template #default="{ row }">
            <span>{{ row.name }}</span>
            <el-tag v-if="row.is_active" size="small" type="success" effect="dark" class="tag-active">
              默认
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="provider" label="Provider" width="150" />
        <el-table-column prop="model" label="模型" min-width="160" />
        <el-table-column prop="base_url" label="Base URL" min-width="200">
          <template #default="{ row }">{{ row.base_url || '-' }}</template>
        </el-table-column>
        <el-table-column prop="reasoning_effort" label="推理强度" width="100">
          <template #default="{ row }">{{ row.reasoning_effort || '-' }}</template>
        </el-table-column>
        <el-table-column prop="max_tokens" label="max_tokens" width="110">
          <template #default="{ row }">{{ row.max_tokens ?? '-' }}</template>
        </el-table-column>
        <el-table-column label="操作" width="300" align="center" fixed="right">
          <template #default="{ row }">
            <el-button
              size="small"
              link
              type="warning"
              :loading="testingId === row.id"
              @click="handleTest(row)"
            >
              测试连接
            </el-button>
            <el-button size="small" link type="success" :disabled="row.is_active" @click="handleActivate(row.id)">
              设为默认
            </el-button>
            <el-button size="small" link type="primary" @click="openDialog(row)">编辑</el-button>
            <el-button size="small" link type="danger" @click="handleDelete(row.id)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <!-- 新建 / 编辑 -->
    <el-dialog v-model="dialogVisible" :title="editingId ? '编辑模型配置' : '新建模型配置'" width="560px">
      <el-form :model="form" label-width="110px">
        <el-form-item label="名称" required>
          <el-input v-model="form.name" placeholder="如 qwen3.8-27b" />
        </el-form-item>
        <el-form-item label="Provider" required>
          <el-input v-model="form.provider" placeholder="如 custom / deepseek-official" />
        </el-form-item>
        <el-form-item label="模型名称" required>
          <el-input v-model="form.model" placeholder="如 qwen3.8-27b" />
        </el-form-item>
        <el-form-item label="Base URL">
          <el-input v-model="form.base_url" :placeholder="baseUrlPlaceholder" />
        </el-form-item>
        <el-form-item label="API Key">
          <el-input v-model="form.api_key" type="password" show-password placeholder="sk-..." />
        </el-form-item>
        <el-form-item label="推理强度">
          <el-select v-model="form.reasoning_effort" clearable placeholder="不指定" style="width: 100%">
            <el-option label="low" value="low" />
            <el-option label="medium" value="medium" />
            <el-option label="high" value="high" />
            <el-option label="max" value="max" />
          </el-select>
        </el-form-item>
        <el-form-item label="max_tokens">
          <el-input-number v-model="form.max_tokens" :min="1" :max="1000000" style="width: 100%" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button :loading="testingDraft" @click="handleTestDraft">测试连接</el-button>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="handleSave">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Key, MagicStick, Plus } from '@element-plus/icons-vue'
import {
  activateModel,
  connectProvider,
  createModel,
  deleteModel,
  listModels,
  listProviders,
  testModel,
  testModelDraft,
  updateModel
} from '@/api/models'
import type { ModelConfig } from '@/types'
import type { ProviderOption } from '@/api/models'

/** 厂商接入：所选厂商、密钥、模型 */
const providers = ref<ProviderOption[]>([])
const hubProvider = ref('')
const hubKey = ref('')
const connecting = ref(false)
const hubModel = ref('')

/** 当前厂商的常用模型与接口地址 */
const hubModels = computed(
  () => providers.value.find((p) => p.provider === hubProvider.value)?.models ?? []
)
const hubBaseUrl = computed(
  () => providers.value.find((p) => p.provider === hubProvider.value)?.base_url ?? ''
)

async function loadProviders() {
  const res = await listProviders()
  providers.value = res.data
  if (!hubProvider.value && res.data.length) {
    hubProvider.value = res.data[0]!.provider
    hubModel.value = res.data[0]!.models[0] ?? ''
  }
}

/** 切换厂商后自动带出该厂商的默认模型 */
function handleProviderChange() {
  hubModel.value = hubModels.value[0] ?? ''
}

async function handleConnect() {
  const key = hubKey.value.trim()
  if (key.length < 8) {
    ElMessage.warning('请粘贴完整的 API Key')
    return
  }
  if (!hubProvider.value || !hubModel.value) {
    ElMessage.warning('请选择厂商与模型')
    return
  }
  connecting.value = true
  try {
    const res = await connectProvider({
      api_key: key,
      provider: hubProvider.value,
      model: hubModel.value
    })
    // 一键接入即设为默认，省去再点一次「设为默认」
    await activateModel(res.data.id)
    ElMessage.success(`已接入并设为默认：${res.data.name}`)
    hubKey.value = ''
    await loadModels()
  } finally {
    connecting.value = false
  }
}

// 表单字段与 Element Plus 组件的 v-model 类型保持一致（空值用 '' / undefined，提交时再转 null）
interface ModelForm {
  name: string
  provider: string
  model: string
  base_url: string
  api_key: string
  reasoning_effort: string
  max_tokens: number | undefined
}

/** 表单值 -> 接口载荷（空串转 null） */
function toPayload(source: ModelForm): Partial<ModelConfig> {
  return {
    name: source.name.trim(),
    provider: source.provider.trim(),
    model: source.model.trim(),
    base_url: source.base_url.trim() || null,
    api_key: source.api_key.trim() || null,
    reasoning_effort: source.reasoning_effort || null,
    max_tokens: source.max_tokens ?? null
  }
}

// 模板属性值里直接写 "//" 会触发 vue-tsc 3.x 的 codegen bug，故放到脚本中
const baseUrlPlaceholder = '如 https://api.deepseek.com/v1'

const models = ref<ModelConfig[]>([])
const loading = ref(false)
const saving = ref(false)
const dialogVisible = ref(false)
const editingId = ref<string | null>(null)
const testingId = ref<string | null>(null)
const testingDraft = ref(false)

const form = reactive<ModelForm>({
  name: '',
  provider: 'custom',
  model: '',
  base_url: '',
  api_key: '',
  reasoning_effort: '',
  max_tokens: undefined
})

async function loadModels() {
  loading.value = true
  try {
    const res = await listModels()
    models.value = res.data
  } finally {
    loading.value = false
  }
}

function openDialog(row?: ModelConfig) {
  editingId.value = row?.id ?? null
  Object.assign(form, {
    name: row?.name ?? '',
    provider: row?.provider ?? 'custom',
    model: row?.model ?? '',
    base_url: row?.base_url ?? '',
    api_key: row?.api_key ?? '',
    reasoning_effort: row?.reasoning_effort ?? '',
    max_tokens: row?.max_tokens ?? undefined
  })
  dialogVisible.value = true
}

async function handleSave() {
  if (!form.name.trim() || !form.provider.trim() || !form.model.trim()) {
    ElMessage.warning('名称、Provider、模型名称不能为空')
    return
  }
  saving.value = true
  try {
    const payload = toPayload(form)
    if (editingId.value) {
      await updateModel(editingId.value, payload)
    } else {
      await createModel(payload)
    }
    ElMessage.success('保存成功')
    dialogVisible.value = false
    await loadModels()
  } finally {
    saving.value = false
  }
}

/** 统一展示探测结果：成功/失败 + 延迟 + 详情 */
function showTestResult(res: { ok: boolean; latency_ms: number; detail: string }) {
  if (res.ok) {
    ElMessage.success(`连接成功（${res.latency_ms}ms）：${res.detail}`)
  } else {
    ElMessage.error(`连接失败（${res.latency_ms}ms）：${res.detail}`)
  }
}

/** 测试已保存配置 */
async function handleTest(row: ModelConfig) {
  testingId.value = row.id
  try {
    const res = await testModel(row.id)
    showTestResult(res.data)
  } finally {
    testingId.value = null
  }
}

/** 测试对话框中未保存的配置 */
async function handleTestDraft() {
  testingDraft.value = true
  try {
    const res = await testModelDraft(toPayload(form))
    showTestResult(res.data)
  } finally {
    testingDraft.value = false
  }
}

async function handleActivate(id: string) {
  await activateModel(id)
  ElMessage.success('已设为默认模型')
  await loadModels()
}

async function handleDelete(id: string) {
  await ElMessageBox.confirm('确定删除该模型配置？', '提示', { type: 'warning' })
  await deleteModel(id)
  ElMessage.success('已删除')
  await loadModels()
}

onMounted(() => {
  loadModels()
  loadProviders()
})
</script>

<style scoped lang="scss">
.tag-active {
  margin-left: 8px;
}

.provider-hub {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 14px 16px 16px;
  margin-bottom: 16px;
  background: linear-gradient(135deg, rgb(93 135 255 / 8%), rgb(124 92 252 / 5%));
  border: 1px solid rgb(93 135 255 / 22%);
  border-radius: 12px;

  .hub-head {
    display: flex;
    align-items: center;
    gap: 10px;
  }

  .hub-icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 34px;
    height: 34px;
    color: #fff;
    background: linear-gradient(135deg, #5d87ff, #7c5cfc);
    border-radius: 9px;
    box-shadow: 0 5px 14px rgb(93 135 255 / 28%);
  }

  .hub-head-text {
    flex: 1;
    min-width: 0;

    h3 {
      margin: 0;
      font-size: 14px;
      font-weight: 700;
      color: var(--app-text-1);
    }

    p {
      margin: 2px 0 0;
      font-size: 11.5px;
      color: var(--app-text-3);
    }
  }

  .hub-badge {
    padding: 2px 9px;
    font-size: 11px;
    color: var(--app-primary);
    background: var(--app-primary-softer);
    border: 1px solid rgb(93 135 255 / 28%);
    border-radius: 999px;
  }

  .hub-form {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }

  .hub-row {
    display: flex;
    gap: 10px;

    .hub-provider {
      flex-shrink: 0;
      width: 210px;
    }

    .hub-grow {
      flex: 1;
      min-width: 0;
    }
  }

  .hub-base-tip {
    margin: 0;
    font-size: 11.5px;
    color: var(--app-text-3);
  }
}
</style>
