<template>
  <div class="srv-page">
    <!-- 状态头卡 -->
    <div class="glass-card hero">
      <div class="hero-top">
        <div class="hero-left">
          <div class="hero-icon">
            <el-icon :size="24"><Monitor /></el-icon>
          </div>
          <div>
            <h2 class="hero-title">
              {{ info?.name ?? 'MCP 服务端' }}
              <el-tag size="small" effect="light" round type="primary" class="transport-tag">
                {{ info?.transport ?? 'streamable-http' }}
              </el-tag>
              <span v-if="testResult" class="status-pill" :class="testResult.ok ? 'ok' : 'fail'">
                <span class="dot" />
                {{ testResult.ok ? `运行正常 · ${testResult.latency_ms}ms` : '连接异常' }}
              </span>
              <span v-else-if="testing" class="status-pill checking">
                <el-icon class="is-loading" :size="12"><Loading /></el-icon>检测中
              </span>
            </h2>
            <p class="page-desc">
              将平台能力以标准 MCP 协议开放，可被 Claude Desktop / Cursor / 其他智能体直接接入
            </p>
            <div class="hero-meta">
              <span class="meta-chip mono">{{ info?.url_path ?? '/platform/mcp' }}</span>
              <span class="meta-chip">{{ info?.tool_count ?? 0 }} 个开放工具</span>
              <span class="meta-chip">
                {{ info?.auth?.token_enabled ? '已开启鉴权 · 个人访问令牌' : '免鉴权 · 内网使用' }}
              </span>
            </div>
          </div>
        </div>
        <el-button
          type="primary"
          :icon="Odometer"
          :loading="testing"
          class="test-btn"
          @click="runTest(true)"
        >
          测试连接
        </el-button>
      </div>

      <!-- 协议链路示意 -->
      <div class="flow-strip">
        <div class="flow-node">
          <span class="fn-icon"><el-icon :size="15"><Link /></el-icon></span>
          <div class="fn-text">
            <span>外部 MCP 客户端</span>
            <small>Claude / Cursor / 其他智能体</small>
          </div>
        </div>
        <el-icon class="flow-arrow"><ArrowRight /></el-icon>
        <div class="flow-node accent">
          <span class="fn-icon"><el-icon :size="15"><Connection /></el-icon></span>
          <div class="fn-text">
            <span>streamable-http</span>
            <small>标准 MCP 协议</small>
          </div>
        </div>
        <el-icon class="flow-arrow"><ArrowRight /></el-icon>
        <div class="flow-node">
          <span class="fn-icon"><el-icon :size="15"><Platform /></el-icon></span>
          <div class="fn-text">
            <span>平台能力</span>
            <small>会话 / Preset / 模型配置检索</small>
          </div>
        </div>
      </div>
    </div>

    <el-alert
      v-if="testResult && !testResult.ok"
      :title="`自测失败：${testResult.error}`"
      type="error"
      show-icon
      :closable="false"
      class="test-alert"
    />

    <!-- 访问鉴权 -->
    <div class="glass-card auth-card">
      <div class="section-head">
        <h3 class="section-title">访问鉴权</h3>
        <span class="section-sub">开启后，外部 MCP 客户端必须携带个人中心创建的访问令牌</span>
      </div>

      <div class="auth-row">
        <div class="auth-info">
          <span class="auth-state" :class="{ on: authEnabled }">
            <i class="dot" />{{ authEnabled ? '已开启鉴权' : '免鉴权访问' }}
          </span>
          <p class="auth-desc">
            <template v-if="authEnabled">
              客户端需在请求头携带 <code>Authorization: Bearer &lt;访问令牌&gt;</code>
              （也支持 <code>X-MCP-Token</code> 或 <code>?token=</code>）。令牌请在
              「个人中心 - 访问令牌」创建，工具调用范围受令牌权限约束。
            </template>
            <template v-else>
              当前允许内网匿名接入，便于平台自闭环；对外开放前建议开启鉴权。
            </template>
          </p>
        </div>
        <el-switch
          v-model="authEnabled"
          :loading="authSaving"
          active-text="开启鉴权"
          inactive-text="关闭"
          @change="saveAuth"
        />
      </div>

      <p v-if="authEnabled" class="tip">
        <el-icon :size="13"><InfoFilled /></el-icon>
        若已将本平台以 MCP 客户端形式接入（地址指向 /platform/mcp），需在该客户端配置中补充访问令牌。
      </p>
    </div>

    <!-- 接入地址 -->
    <div class="glass-card">
      <div class="section-head">
        <h3 class="section-title">接入地址</h3>
        <span class="section-sub">复制以下任一配置到 MCP 客户端即可接入</span>
      </div>

      <div class="url-box" v-loading="loading">
        <el-icon class="url-icon"><Link /></el-icon>
        <span class="mono url-text">{{ info?.url ?? '' }}</span>
        <el-button
          size="small"
          type="primary"
          :icon="CopyDocument"
          class="copy-btn"
          @click="copyText(info?.url ?? '', '接入地址已复制')"
        >
          复制地址
        </el-button>
      </div>

      <div class="config-block">
        <div class="config-head">
          <span class="ch-left">
            <i class="win-dot r" /><i class="win-dot y" /><i class="win-dot g" />
            客户端配置（JSON）
          </span>
          <el-button
            size="small"
            text
            type="primary"
            :icon="CopyDocument"
            @click="copyText(configJson, '配置已复制')"
          >
            复制配置
          </el-button>
        </div>
        <pre class="config-pre mono">{{ configJson }}</pre>
      </div>

      <p class="tip">
        <el-icon :size="13"><InfoFilled /></el-icon>
        部署到服务器时，请将地址中的主机替换为实际 IP 或域名后使用。
      </p>
    </div>

    <!-- 开放工具 -->
    <div class="glass-card">
      <div class="section-head">
        <h3 class="section-title">开放工具</h3>
        <span class="count-badge">{{ info?.tool_count ?? 0 }} 个工具</span>
      </div>

      <div v-loading="loading" class="tool-grid">
        <div v-for="t in info?.tools ?? []" :key="t.name" class="srv-tool-card">
          <div class="t-head">
            <span class="t-icon"><el-icon :size="13"><Tools /></el-icon></span>
            <span class="t-name mono">{{ t.name }}</span>
          </div>
          <p class="t-desc">{{ t.description || '暂无描述' }}</p>
          <div v-if="t.params.length" class="t-params">
            <span
              v-for="p in t.params"
              :key="p.name"
              class="param-chip mono"
              :class="{ required: p.required }"
              :title="p.required ? '必填参数' : '可选参数'"
            >
              {{ p.name }}: {{ p.type }}<b v-if="p.required">*</b>
            </span>
          </div>
        </div>
        <el-empty v-if="!loading && !info?.tools?.length" description="暂无开放工具" :image-size="70" />
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  ArrowRight,
  Connection,
  CopyDocument,
  InfoFilled,
  Link,
  Loading,
  Monitor,
  Odometer,
  Platform,
  Tools
} from '@element-plus/icons-vue'
import { getPlatformServerInfo, testPlatformServer, updatePlatformServerAuth } from '@/api/mcp'
import type { PlatformServerInfo, PlatformServerTestResult } from '@/types'

const info = ref<PlatformServerInfo | null>(null)
const loading = ref(false)
const testing = ref(false)
const testResult = ref<PlatformServerTestResult | null>(null)
const authEnabled = ref(false)
const authSaving = ref(false)

/** 主流 MCP 客户端（Claude Desktop / Cursor 等）的接入配置格式 */
const configJson = computed(() => {
  const server: Record<string, unknown> = {
    type: info.value?.transport ?? 'streamable-http',
    url: info.value?.url ?? ''
  }
  // 开启鉴权后，客户端必须携带个人中心创建的访问令牌
  if (info.value?.auth?.token_enabled) {
    server.headers = { Authorization: 'Bearer wf_pat_你的访问令牌' }
  }
  return JSON.stringify(
    {
      mcpServers: {
        [info.value?.name ?? 'aiops-platform']: server
      }
    },
    null,
    2
  )
})

async function loadInfo() {
  loading.value = true
  try {
    const res = await getPlatformServerInfo()
    info.value = res.data
    authEnabled.value = Boolean(res.data.auth?.token_enabled)
  } finally {
    loading.value = false
  }
}

/** 切换鉴权开关；失败时回退 UI 状态 */
async function saveAuth(value: string | number | boolean) {
  const enabled = Boolean(value)
  authSaving.value = true
  try {
    const res = await updatePlatformServerAuth(enabled)
    authEnabled.value = res.data.token_enabled
    if (info.value) info.value.auth = res.data
    ElMessage.success(
      res.data.token_enabled
        ? '已开启鉴权：请使用个人中心创建的访问令牌'
        : '已关闭鉴权：内网可匿名访问'
    )
  } catch {
    authEnabled.value = !enabled
  } finally {
    authSaving.value = false
  }
}

async function runTest(showToast = false) {
  testing.value = true
  try {
    const res = await testPlatformServer()
    testResult.value = res.data
    if (showToast && res.data.ok) {
      ElMessage.success(`连接正常：${res.data.tool_count} 个工具可用，耗时 ${res.data.latency_ms}ms`)
    }
  } finally {
    testing.value = false
  }
}

/** 复制到剪贴板（含非安全上下文回退） */
async function copyText(text: string, label: string) {
  if (!text) return
  try {
    await navigator.clipboard.writeText(text)
  } catch {
    const ta = document.createElement('textarea')
    ta.value = text
    document.body.appendChild(ta)
    ta.select()
    document.execCommand('copy')
    document.body.removeChild(ta)
  }
  ElMessage.success(label)
}

onMounted(async () => {
  await loadInfo()
  runTest()
})
</script>

<style scoped lang="scss">
.srv-page {
  position: relative;
  min-height: 100%;
  padding: 20px;
  overflow: hidden;
  background: linear-gradient(135deg, #f8fafc 0%, #f0f9ff 50%, #faf5ff 100%);
  display: flex;
  flex-direction: column;
  gap: 16px;

  // 氛围光斑
  &::before,
  &::after {
    position: absolute;
    content: '';
    border-radius: 50%;
    pointer-events: none;
  }

  &::before {
    top: -120px;
    left: 8%;
    width: 420px;
    height: 420px;
    background: radial-gradient(circle, rgb(56 189 248 / 12%), transparent 65%);
  }

  &::after {
    right: 4%;
    bottom: -140px;
    width: 460px;
    height: 460px;
    background: radial-gradient(circle, rgb(124 92 252 / 12%), transparent 65%);
  }
}

.glass-card {
  position: relative;
  z-index: 1;
  // 页面为 flex 纵向布局：禁止卡片被压缩裁剪内容
  flex-shrink: 0;
  background: rgb(255 255 255 / 88%);
  backdrop-filter: blur(12px);
  border: 1px solid rgb(148 163 184 / 15%);
  border-radius: 16px;
  box-shadow: 0 4px 24px rgb(15 23 42 / 5%);
  padding: 20px 24px;
}

.hero {
  overflow: hidden;

  // 右上角装饰光晕
  &::before {
    position: absolute;
    top: -70px;
    right: -50px;
    width: 280px;
    height: 280px;
    content: '';
    background: radial-gradient(circle, rgb(99 102 241 / 14%), transparent 65%);
    pointer-events: none;
  }

  .hero-top {
    position: relative;
    display: flex;
    align-items: center;
    justify-content: space-between;
  }

  .hero-left {
    display: flex;
    align-items: center;
    gap: 14px;
  }

  .hero-icon {
    width: 46px;
    height: 46px;
    border-radius: 13px;
    background: linear-gradient(135deg, #0ea5e9 0%, #6366f1 100%);
    display: flex;
    align-items: center;
    justify-content: center;
    color: #fff;
    box-shadow: 0 6px 16px rgb(99 102 241 / 30%);
    flex-shrink: 0;
  }

  .hero-title {
    margin: 0;
    font-size: 18px;
    font-weight: 600;
    color: #1e293b;
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
  }

  .page-desc {
    margin: 5px 0 0;
    font-size: 12px;
    color: #64748b;
  }

  .hero-meta {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin-top: 9px;
  }

  .meta-chip {
    padding: 2px 10px;
    font-size: 11px;
    color: #475569;
    background: rgb(148 163 184 / 10%);
    border: 1px solid rgb(148 163 184 / 18%);
    border-radius: 999px;
  }
}

// 协议链路示意
.flow-strip {
  position: relative;
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 18px;
  padding: 12px 14px;
  background: linear-gradient(135deg, rgb(93 135 255 / 5%), rgb(124 92 252 / 5%));
  border: 1px solid rgb(93 135 255 / 14%);
  border-radius: 12px;

  .flow-node {
    flex: 1;
    display: flex;
    align-items: center;
    gap: 10px;
    min-width: 0;
    padding: 9px 12px;
    background: rgb(255 255 255 / 85%);
    border: 1px solid rgb(148 163 184 / 16%);
    border-radius: 10px;
    box-shadow: 0 2px 8px rgb(15 23 42 / 3%);
    transition: all 0.2s;

    &:hover {
      border-color: rgb(93 135 255 / 40%);
      box-shadow: 0 4px 12px rgb(93 135 255 / 12%);
    }

    &.accent .fn-icon {
      background: linear-gradient(135deg, #7c5cfc 0%, #5d87ff 100%);
    }
  }

  .fn-icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 30px;
    height: 30px;
    color: #fff;
    background: linear-gradient(135deg, #38bdf8 0%, #6366f1 100%);
    border-radius: 8px;
    flex-shrink: 0;
  }

  .fn-text {
    display: flex;
    flex-direction: column;
    min-width: 0;

    span {
      font-size: 12.5px;
      font-weight: 600;
      color: #1e293b;
      white-space: nowrap;
    }

    small {
      font-size: 11px;
      color: #94a3b8;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
  }

  .flow-arrow {
    color: #94a3b8;
    flex-shrink: 0;
  }

  @media (max-width: 900px) {
    flex-direction: column;
    align-items: stretch;

    .flow-arrow {
      align-self: center;
      transform: rotate(90deg);
    }
  }
}

.status-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 11px;
  font-size: 12px;
  font-weight: 500;
  border-radius: 999px;

  .dot {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: currentcolor;
  }

  &.ok {
    color: #15803d;
    background: rgb(22 163 74 / 10%);

    .dot {
      animation: pulse-dot 1.6s ease-in-out infinite;
    }
  }

  &.fail {
    color: #dc2626;
    background: rgb(220 38 38 / 10%);
  }

  &.checking {
    color: #0369a1;
    background: rgb(14 165 233 / 10%);
  }
}

@keyframes pulse-dot {
  0%,
  100% {
    opacity: 0.35;
  }

  50% {
    opacity: 1;
  }
}

.test-btn {
  border: none;
  background: linear-gradient(135deg, #5d87ff 0%, #7c5cfc 100%);
  box-shadow: 0 4px 12px rgb(93 135 255 / 30%);
  transition: all 0.2s;
  flex-shrink: 0;

  &:hover,
  &:focus {
    background: linear-gradient(135deg, #4f77f0 0%, #6d4df0 100%);
    transform: translateY(-1px);
    box-shadow: 0 6px 16px rgb(93 135 255 / 40%);
  }
}

.test-alert {
  border-radius: 12px;
}

// 访问鉴权
.auth-card {
  .auth-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
  }

  .auth-info {
    min-width: 0;
  }

  .auth-state {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 13px;
    font-weight: 600;
    color: #64748b;

    .dot {
      width: 7px;
      height: 7px;
      border-radius: 50%;
      background: currentcolor;
    }

    &.on {
      color: #15803d;
    }
  }

  .auth-desc {
    margin: 6px 0 0;
    font-size: 12px;
    color: #64748b;
    line-height: 1.7;

    code {
      padding: 1px 5px;
      font-size: 11px;
      color: #334155;
      background: #f1f5f9;
      border-radius: 4px;
    }
  }
}

.section-head {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 14px;

  .section-title {
    display: flex;
    align-items: center;
    gap: 8px;
    margin: 0;
    font-size: 15px;
    font-weight: 600;
    color: #1e293b;

    &::before {
      width: 4px;
      height: 15px;
      content: '';
      background: linear-gradient(180deg, #38bdf8 0%, #6366f1 100%);
      border-radius: 2px;
    }
  }

  .section-sub {
    font-size: 12px;
    color: #94a3b8;
  }

  .count-badge {
    padding: 2px 10px;
    font-size: 12px;
    color: #4f46e5;
    background: rgb(93 135 255 / 10%);
    border-radius: 999px;
  }
}

.url-box {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 14px;
  background: linear-gradient(135deg, rgb(93 135 255 / 6%), rgb(124 92 252 / 6%));
  border: 1px solid rgb(93 135 255 / 18%);
  border-radius: 12px;
  transition: all 0.2s;

  &:hover {
    border-color: rgb(93 135 255 / 40%);
    box-shadow: 0 4px 14px rgb(93 135 255 / 10%);
  }

  .url-icon {
    color: #5d87ff;
    flex-shrink: 0;
  }

  .url-text {
    flex: 1;
    font-size: 13px;
    color: #1e293b;
    word-break: break-all;
    user-select: all;
  }

  .copy-btn {
    flex-shrink: 0;
    border: none;
    background: linear-gradient(135deg, #5d87ff 0%, #7c5cfc 100%);

    &:hover,
    &:focus {
      background: linear-gradient(135deg, #4f77f0 0%, #6d4df0 100%);
    }
  }
}

.config-block {
  margin-top: 12px;
  border: 1px solid #e6edf5;
  border-radius: 12px;
  overflow: hidden;

  .config-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 8px 14px;
    font-size: 12px;
    color: #64748b;
    background: #f8fafc;
    border-bottom: 1px solid #eef2f7;

    .ch-left {
      display: inline-flex;
      align-items: center;
      gap: 6px;
    }

    .win-dot {
      width: 9px;
      height: 9px;
      border-radius: 50%;

      &.r {
        background: #f87171;
      }

      &.y {
        background: #fbbf24;
      }

      &.g {
        background: #34d399;
      }
    }
  }

  .config-pre {
    margin: 0;
    padding: 14px;
    font-size: 12.5px;
    line-height: 1.7;
    color: #e2e8f0;
    background: linear-gradient(180deg, #111827 0%, #0f172a 100%);
    overflow-x: auto;
  }
}

.tip {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: 12px 0 0;
  font-size: 12px;
  color: #94a3b8;
}

.mono {
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
}

.tool-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
  gap: 12px;
  min-height: 80px;
}

.srv-tool-card {
  position: relative;
  overflow: hidden;
  border: 1px solid rgb(148 163 184 / 18%);
  border-radius: 12px;
  padding: 14px;
  background: rgb(248 250 252 / 60%);
  transition: all 0.2s;

  // 悬停时顶部渐变线
  &::before {
    position: absolute;
    top: 0;
    right: 0;
    left: 0;
    height: 2px;
    content: '';
    background: linear-gradient(90deg, #38bdf8 0%, #6366f1 100%);
    opacity: 0;
    transition: opacity 0.2s;
  }

  &:hover {
    border-color: #5d87ff;
    box-shadow: 0 4px 14px rgb(93 135 255 / 12%);
    transform: translateY(-2px);

    &::before {
      opacity: 1;
    }
  }

  .t-head {
    display: flex;
    align-items: center;
    gap: 8px;
  }

  .t-icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 24px;
    height: 24px;
    color: #fff;
    background: linear-gradient(135deg, #38bdf8 0%, #6366f1 100%);
    border-radius: 7px;
    flex-shrink: 0;
  }

  .t-name {
    font-size: 13px;
    font-weight: 600;
    color: #1e293b;
  }

  .t-desc {
    margin: 8px 0 0;
    font-size: 12px;
    color: #64748b;
    line-height: 1.6;
  }

  .t-params {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    margin-top: 10px;
  }

  .param-chip {
    padding: 2px 8px;
    font-size: 11px;
    color: #475569;
    background: #f1f5f9;
    border-radius: 6px;

    &.required {
      color: #1d4ed8;
      background: rgb(59 130 246 / 10%);
    }

    b {
      color: #ef4444;
    }
  }
}
</style>
