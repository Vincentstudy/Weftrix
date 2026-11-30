<template>
  <div class="app-shell">
    <AppSidebar />

    <div class="app-body">
      <AppHeader @open-settings="settingsVisible = true" />
      <TabsBar />

      <main class="app-content">
        <router-view v-slot="{ Component }">
          <transition name="fade-slide" mode="out-in">
            <component :is="Component" />
          </transition>
        </router-view>
      </main>
    </div>

    <SettingsDrawer v-model="settingsVisible" />

    <!-- 首次登录且平台没有任何模型配置：引导接入 DeepSeek -->
    <el-dialog
      v-model="modelDialogVisible"
      class="model-onboarding-dialog"
      width="780px"
      align-center
      :close-on-click-modal="false"
      :close-on-press-escape="false"
      destroy-on-close
    >
      <template #header>
        <div class="mo-head">
          <div class="mo-head__icon">
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path
                d="M12 2l2.2 6.1L20 10l-5.8 1.9L12 18l-2.2-6.1L4 10l5.8-1.9L12 2z"
                fill="currentColor"
              />
            </svg>
          </div>
          <div class="mo-head__text">
            <div class="mo-title">还差一步，就能开始对话</div>
            <div class="mo-sub">平台尚未配置任何模型，先接入 DeepSeek 深度求索即可使用</div>
          </div>
          <span class="mo-badge">推荐</span>
        </div>
      </template>

      <div class="mo-body">
        <div class="mo-alert">
          <el-icon><WarningFilled /></el-icon>
          <span>检测到模型列表为空。完成配置后可随时在「设置 → 模型配置」中新增其他模型。</span>
        </div>

        <div class="mo-provider">
          <div class="mo-provider__logo">DS</div>
          <div class="mo-provider__info">
            <div class="mo-provider__name">DeepSeek 深度求索</div>
            <div class="mo-provider__desc">OpenAI 兼容接口，保存后立即生效并自动启用</div>
          </div>
          <div class="mo-provider__state">已选择</div>
        </div>

        <div class="mo-form">
          <label class="mo-label">模型</label>
          <el-select v-model="modelChoice" class="mo-select">
            <el-option label="deepseek-chat（通用对话）" value="deepseek-chat" />
            <el-option label="deepseek-reasoner（深度推理）" value="deepseek-reasoner" />
          </el-select>

          <label class="mo-label">API Key</label>
          <el-input
            v-model="apiKey"
            type="password"
            show-password
            placeholder="请粘贴 DeepSeek API Key，例如 sk-xxxxxxxx"
            class="mo-input"
            @keyup.enter="saveModel"
          />
          <div class="mo-help">
            <span>密钥仅保存在本平台数据库，不会外传</span>
            <a href="https://platform.deepseek.com/api_keys" target="_blank" rel="noreferrer">
              获取 API Key →
            </a>
          </div>
          <div v-if="modelError" class="mo-error">{{ modelError }}</div>
        </div>
      </div>

      <template #footer>
        <div class="mo-footer">
          <button type="button" class="mo-later" @click="modelDialogVisible = false">稍后配置</button>
          <button type="button" class="mo-save" :disabled="modelSaving" @click="saveModel">
            <el-icon v-if="modelSaving" class="is-loading"><Loading /></el-icon>
            <span>{{ modelSaving ? '正在保存…' : '保存并开始使用' }}</span>
          </button>
        </div>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Loading, WarningFilled } from '@element-plus/icons-vue'
import AppHeader from './components/AppHeader.vue'
import AppSidebar from './components/AppSidebar.vue'
import SettingsDrawer from './components/SettingsDrawer.vue'
import TabsBar from './components/TabsBar.vue'
import { connectProvider, listModels } from '@/api/models'
import { useAppStore } from '@/store/app'

const route = useRoute()
const app = useAppStore()
const settingsVisible = ref(false)

// 无模型引导：登录后检测模型列表，为空则弹出配置对话框
const modelDialogVisible = ref(false)
const apiKey = ref('')
const modelChoice = ref('deepseek-chat')
const modelSaving = ref(false)
const modelError = ref('')

onMounted(() => {
  app.init()
  void checkModels()
})

async function checkModels() {
  try {
    const res = await listModels()
    modelDialogVisible.value = res.data.length === 0
  } catch {
    // 接口异常时静默，避免影响正常使用
  }
}

async function saveModel() {
  const key = apiKey.value.trim()
  if (!key) {
    modelError.value = '请输入 DeepSeek API Key'
    return
  }
  modelSaving.value = true
  modelError.value = ''
  try {
    await connectProvider({
      api_key: key,
      provider: 'deepseek-official',
      model: modelChoice.value,
      name: `DeepSeek · ${modelChoice.value}`
    })
    modelDialogVisible.value = false
    apiKey.value = ''
    ElMessage.success('DeepSeek 模型已配置，可以开始对话了')
    // 通知聊天页重新拉取模型列表（无需刷新页面）
    window.dispatchEvent(new Event('aiops:models-updated'))
  } catch (err) {
    const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail
    modelError.value = detail || '保存失败，请检查 API Key 后重试'
  } finally {
    modelSaving.value = false
  }
}

// 路由变化时同步多标签页
watch(
  () => route.path,
  () => {
    app.addTab({ path: route.path, title: (route.meta.title as string) ?? '' })
  },
  { immediate: true }
)
</script>

<style scoped lang="scss">
.app-shell {
  display: flex;
  width: 100%;
  height: 100vh;
  overflow: hidden;
  background: var(--app-bg);
}

.app-body {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.app-content {
  flex: 1;
  min-height: 0;
  overflow: hidden;
  background: var(--app-bg-gradient);
}

/* ---- 无模型引导对话框 ---- */
.mo-head {
  display: flex;
  gap: 14px;
  align-items: flex-start;
  padding: 24px 26px 22px;
  color: #fff;
  background:
    radial-gradient(circle at 88% 12%, rgb(129 140 248 / 35%), transparent 55%),
    linear-gradient(135deg, #0b1220 0%, #1e1b4b 58%, #312e81 100%);

  &__icon {
    display: flex;
    flex: none;
    align-items: center;
    justify-content: center;
    width: 46px;
    height: 46px;
    color: #fff;
    background: linear-gradient(135deg, #6366f1, #8b5cf6);
    border-radius: 14px;
    box-shadow: 0 10px 24px rgb(99 102 241 / 35%);

    svg {
      width: 24px;
      height: 24px;
    }
  }

  &__text {
    min-width: 0;
  }

  .mo-title {
    font-size: 19px;
    font-weight: 700;
    letter-spacing: 0.2px;
  }

  .mo-sub {
    margin-top: 6px;
    font-size: 12.5px;
    line-height: 1.6;
    color: #c7d2fe;
  }

  .mo-badge {
    flex: none;
    padding: 4px 12px;
    margin-left: auto;
    font-size: 11.5px;
    font-weight: 600;
    color: #c7d2fe;
    letter-spacing: 0.4px;
    background: rgb(129 140 248 / 18%);
    border: 1px solid rgb(165 180 252 / 35%);
    border-radius: 999px;
  }
}

.mo-body {
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding: 20px 26px 6px;
}

.mo-alert {
  display: flex;
  gap: 8px;
  align-items: center;
  padding: 10px 14px;
  font-size: 12.5px;
  line-height: 1.55;
  color: #92400e;
  background: #fffbeb;
  border: 1px solid #fde68a;
  border-radius: 10px;

  .el-icon {
    flex: none;
    font-size: 15px;
  }
}

.mo-provider {
  display: flex;
  gap: 14px;
  align-items: center;
  padding: 14px 16px;
  background: linear-gradient(135deg, rgb(99 102 241 / 8%), rgb(139 92 246 / 4%));
  border: 1px solid rgb(99 102 241 / 35%);
  border-radius: 14px;

  &__logo {
    display: flex;
    flex: none;
    align-items: center;
    justify-content: center;
    width: 44px;
    height: 44px;
    font-size: 15px;
    font-weight: 800;
    color: #4f46e5;
    letter-spacing: 0.5px;
    background: #eef2ff;
    border-radius: 12px;
  }

  &__info {
    min-width: 0;
  }

  &__name {
    font-size: 14px;
    font-weight: 700;
    color: var(--app-text);
  }

  &__desc {
    margin-top: 3px;
    font-size: 12px;
    color: var(--app-text-2);
  }

  &__state {
    flex: none;
    padding: 3px 10px;
    margin-left: auto;
    font-size: 11.5px;
    font-weight: 600;
    color: #4f46e5;
    background: #eef2ff;
    border-radius: 999px;
  }
}

.mo-form {
  display: flex;
  flex-direction: column;
  gap: 8px;

  .mo-label {
    margin-top: 2px;
    font-size: 12.5px;
    font-weight: 600;
    color: var(--app-text);
  }

  .mo-select,
  .mo-input {
    width: 100%;
  }
}

.mo-help {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  font-size: 11.5px;
  color: var(--app-text-3);

  a {
    flex: none;
    color: #6366f1;
    text-decoration: none;

    &:hover {
      text-decoration: underline;
    }
  }
}

.mo-error {
  padding: 8px 10px;
  font-size: 12px;
  color: #dc2626;
  background: #fef2f2;
  border: 1px solid #fecaca;
  border-radius: 8px;
}

.mo-footer {
  display: flex;
  gap: 10px;
  justify-content: flex-end;
  padding: 16px 26px 20px;
  border-top: 1px solid var(--app-border);
}

.mo-later {
  padding: 9px 18px;
  font-size: 12.5px;
  color: var(--app-text-2);
  cursor: pointer;
  background: transparent;
  border: 1px solid var(--app-border);
  border-radius: 9px;
  transition: all 0.16s ease;

  &:hover {
    color: var(--app-text);
    background: var(--app-surface-soft);
  }
}

.mo-save {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  padding: 9px 22px;
  font-size: 12.5px;
  font-weight: 600;
  color: #fff;
  cursor: pointer;
  background: linear-gradient(135deg, #6366f1, #7c3aed);
  border: none;
  border-radius: 9px;
  box-shadow: 0 8px 20px rgb(99 102 241 / 32%);
  transition: all 0.16s ease;

  &:hover:not(:disabled) {
    filter: brightness(1.06);
    transform: translateY(-1px);
  }

  &:disabled {
    cursor: not-allowed;
    opacity: 0.7;
    box-shadow: none;
    transform: none;
  }
}
</style>

<!-- 弹窗挂载到 body，容器本身使用非 scoped 样式 -->
<style lang="scss">
.model-onboarding-dialog.el-dialog {
  width: min(780px, 92vw) !important;
  overflow: hidden;
  background: var(--app-surface);
  border-radius: 18px;
  box-shadow: 0 30px 80px rgb(15 23 42 / 32%);

  .el-dialog__header {
    padding: 0;
    margin: 0;
  }

  .el-dialog__body {
    padding: 0;
  }

  .el-dialog__footer {
    padding: 0;
  }

  .el-dialog__headerbtn {
    top: 18px;
    right: 14px;

    .el-dialog__close {
      color: rgb(199 210 254 / 70%);

      &:hover {
        color: #fff;
      }
    }
  }

  /* 深色模式适配 */
  html.dark & {
    .mo-alert {
      color: #fcd34d;
      background: rgb(120 53 15 / 35%);
      border-color: rgb(245 158 11 / 35%);
    }

    .mo-provider {
      background: linear-gradient(135deg, rgb(99 102 241 / 14%), rgb(139 92 246 / 8%));
    }

    .mo-provider__logo {
      color: #c7d2fe;
      background: rgb(99 102 241 / 22%);
    }

    .mo-provider__state {
      color: #c7d2fe;
      background: rgb(99 102 241 / 22%);
    }

    .mo-error {
      color: #fca5a5;
      background: rgb(127 29 29 / 35%);
      border-color: rgb(239 68 68 / 35%);
    }
  }
}
</style>
