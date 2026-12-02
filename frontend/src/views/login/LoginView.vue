<template>
  <div class="login-page">

    <!-- 左上角品牌标识 -->
    <header class="site-head">
      <div class="brand">
        <span class="brand-mark" aria-hidden="true">
          <img src="/logo.png?v=3" alt="" />
        </span>
        <div class="brand-text">
          <span class="brand-word">LiAgent</span>
          <span class="brand-sub">Intelligent Agent Platform</span>
        </div>
      </div>
      <div class="head-meta">
        <span class="status-dot" />
        <span>System Online</span>
        <span class="head-divider" />
        <span>v0.1.0</span>
      </div>
    </header>

    <main class="login-main">
      <!-- 左：品牌叙述 -->
      <section class="intro">
        <p class="kicker"><span class="kicker-rule" />LiAgent Console</p>
        <h1>让智能成为<br /><span class="title-accent">基础设施</span></h1>
        <p class="lead">
          LiAgent 将模型、工具与知识编排为可运行、可观测、可治理的智能体系统，
          让复杂任务在受控环境中自动完成。
        </p>

        <ul class="facts">
          <li>
            <span class="fact-num">01</span>
            <div class="fact-body">
              <b>可控运行</b>
              <p>私有化部署，模型与数据不出边界。</p>
            </div>
          </li>
          <li>
            <span class="fact-num">02</span>
            <div class="fact-body">
              <b>过程可查</b>
              <p>完整轨迹与审计，可逐步复盘。</p>
            </div>
          </li>
          <li>
            <span class="fact-num">03</span>
            <div class="fact-body">
              <b>结果可用</b>
              <p>文档表格直接落到工作区。</p>
            </div>
          </li>
          <li>
            <span class="fact-num">04</span>
            <div class="fact-body">
              <b>协作扩展</b>
              <p>多智能体、MCP 与定时任务。</p>
            </div>
          </li>
        </ul>

        <div class="intro-meta">
          <span>PRIVATE DEPLOYMENT</span>
          <span class="meta-dot" />
          <span>AUDIT READY</span>
          <span class="meta-dot" />
          <span>MULTI-MODEL</span>
        </div>
      </section>


      <!-- 右：登录面板 -->
      <section class="panel">

        <header class="panel-head">
          <p class="panel-kicker">Secure Access</p>
          <h2>登录控制台</h2>
          <p class="panel-sub">使用平台账号继续</p>
        </header>

        <!-- 登录方式切换 -->
        <div v-if="smsEnabled" class="login-tabs">
          <button
            type="button"
            class="login-tab"
            :class="{ active: loginMode === 'password' }"
            @click="switchMode('password')"
          >
            <el-icon :size="14"><Lock /></el-icon>
            <span>账号密码</span>
          </button>
          <button
            type="button"
            class="login-tab"
            :class="{ active: loginMode === 'sms' }"
            @click="switchMode('sms')"
          >
            <el-icon :size="14"><Iphone /></el-icon>
            <span>手机验证码</span>
          </button>
        </div>

        <el-form :model="form" size="large" @submit.prevent="submit">
          <!-- 账号密码登录 -->
          <div v-if="loginMode === 'password'" class="form-panel">
            <el-form-item>
              <el-input
                v-model="form.username"
                class="login-input"
                placeholder="请输入用户名"
                :prefix-icon="User"
                autocomplete="username"
                @keyup.enter="onSubmit"
              />
            </el-form-item>
            <el-form-item>
              <el-input
                v-model="form.password"
                class="login-input"
                type="password"
                placeholder="请输入密码"
                :prefix-icon="Lock"
                show-password
                autocomplete="current-password"
                @keyup.enter="onSubmit"
              />
            </el-form-item>

            <div class="options-row">
              <div class="options-left">
                <el-checkbox v-model="remember" class="remember-check">记住密码</el-checkbox>
                <el-checkbox v-if="ldapEnabled" v-model="useLdap" class="remember-check">
                  LDAP 登录
                </el-checkbox>
              </div>
              <span class="forgot-hint">忘记密码请联系管理员</span>
            </div>

            <el-button
              class="login-btn"
              type="primary"
              :loading="loading"
              native-type="submit"
              @click="onSubmit"
            >
              <span>进入控制台</span>
              <el-icon class="btn-arrow"><ArrowRight /></el-icon>
            </el-button>
          </div>

          <!-- 手机验证码登录 -->
          <div v-else class="form-panel">
            <el-form-item>
              <el-input
                v-model="form.phone"
                class="login-input"
                placeholder="请输入已绑定的手机号"
                :prefix-icon="Iphone"
                maxlength="11"
                autocomplete="tel"
                @keyup.enter="onSmsSubmit"
              />
            </el-form-item>
            <el-form-item class="code-item">
              <el-input
                v-model="form.code"
                class="login-input code-input"
                placeholder="请输入 6 位验证码"
                :prefix-icon="Message"
                maxlength="6"
                autocomplete="one-time-code"
                @keyup.enter="onSmsSubmit"
              >
                <template #suffix>
                  <button
                    type="button"
                    class="send-code-btn"
                    :class="{ disabled: countdown > 0 || sending }"
                    :disabled="countdown > 0 || sending"
                    @click.stop="onSendCode"
                  >
                    {{ countdown > 0 ? `${countdown}s 后重发` : sending ? '发送中…' : '获取验证码' }}
                  </button>
                </template>
              </el-input>
            </el-form-item>

            <div v-if="debugCode" class="debug-hint" @click="fillDebugCode">
              <el-icon :size="12"><InfoFilled /></el-icon>
              <span>调试验证码 <b>{{ debugCode }}</b> · 点击填入</span>
            </div>

            <el-button
              class="login-btn sms-btn"
              type="primary"
              :loading="smsLoading"
              native-type="submit"
              @click="onSmsSubmit"
            >
              <span>进入控制台</span>
              <el-icon class="btn-arrow"><ArrowRight /></el-icon>
            </el-button>
          </div>

          <template v-if="loginMode === 'password'">
            <div v-if="oidcEnabled" class="divider">
              <span>或</span>
            </div>

            <el-button
              v-if="oidcEnabled"
              class="ldap-btn sso-btn"
              plain
              @click="startSso"
            >
              <el-icon :size="16"><Key /></el-icon>
              {{ oidcButtonText }}
            </el-button>

            <p v-if="useLdap || oidcEnabled" class="login-hint" :class="{ ldap: useLdap }">
              <el-icon :size="13"><InfoFilled /></el-icon>
              {{
                useLdap
                  ? '登录时将使用企业 LDAP 目录校验账号密码'
                  : '也可使用统一身份认证单点登录'
              }}
            </p>
          </template>

          <p v-else class="login-hint sms-hint">
            <el-icon :size="13"><InfoFilled /></el-icon>
            验证码发送至账号已绑定的手机号，5 分钟内有效
          </p>
        </el-form>

        <footer class="panel-foot">
          <el-icon :size="12"><Lock /></el-icon>
          <span>加密会话 · TLS 1.3</span>
        </footer>
      </section>
    </main>

    <footer class="page-foot">
      <span>© {{ year }} LIAGENT</span>
      <span>PRIVATE CLOUD · v0.1.0</span>
    </footer>
  </div>
</template>

<script setup lang="ts">
import { reactive, ref, onMounted, onBeforeUnmount } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  ArrowRight,
  InfoFilled,
  Iphone,
  Key,
  Lock,
  Message,
  User
} from '@element-plus/icons-vue'
import { fetchLoginMethods, login, sendSmsCode, setToken, smsLogin } from '@/api/auth'

const router = useRouter()
const route = useRoute()
const loading = ref(false)
const remember = ref(false)
const useLdap = ref(false)
const ldapEnabled = ref(false)
const oidcEnabled = ref(false)
const oidcButtonText = ref('一键单点登录')
const year = new Date().getFullYear()
const form = reactive({ username: '', password: '', phone: '', code: '' })

/* ---- 手机验证码登录 ---- */
const loginMode = ref<'password' | 'sms'>('password')
const smsEnabled = ref(false)
const smsLoading = ref(false)
const sending = ref(false)
const countdown = ref(0)
const debugCode = ref('')
let countdownTimer: number | undefined

const PHONE_RE = /^1[3-9]\d{9}$/

const STORAGE = {
  remember: 'aiops_login_remember',
  username: 'aiops_login_username',
  password: 'aiops_login_password',
  ldap: 'aiops_login_ldap',
  phone: 'aiops_login_phone'
}

function encode(text: string): string {
  return btoa(encodeURIComponent(text))
}

function decode(text: string): string {
  try {
    return decodeURIComponent(atob(text))
  } catch {
    return ''
  }
}

onMounted(async () => {
  // OIDC 回调带回的平台令牌：写入本地登录态后直接进入系统
  const ssoToken = route.query.sso_token as string | undefined
  if (ssoToken) {
    setToken(ssoToken)
    ElMessage.success('单点登录成功')
    router.replace((route.query.redirect as string) || '/chat')
    return
  }
  const ssoError = route.query.sso_error as string | undefined
  if (ssoError) {
    ElMessage.error(ssoError)
  }

  form.username = localStorage.getItem(STORAGE.username) || ''
  form.password = decode(localStorage.getItem(STORAGE.password) || '')
  form.phone = localStorage.getItem(STORAGE.phone) || ''
  remember.value = localStorage.getItem(STORAGE.remember) === '1' && !!form.password
  useLdap.value = localStorage.getItem(STORAGE.ldap) === '1'

  // 外部认证入口由后端开关决定：OIDC 启用时才显示单点登录按钮
  try {
    const res = await fetchLoginMethods()
    oidcEnabled.value = res.data.oidc_enabled
    ldapEnabled.value = res.data.ldap_enabled
    oidcButtonText.value = res.data.oidc_button_text || '一键单点登录'
    smsEnabled.value = !!res.data.sms_enabled
    if (!ldapEnabled.value) useLdap.value = false
  } catch {
    ldapEnabled.value = false
    oidcEnabled.value = false
    smsEnabled.value = false
  }
})

onBeforeUnmount(() => {
  if (countdownTimer) window.clearInterval(countdownTimer)
})

function switchMode(mode: 'password' | 'sms') {
  if (loginMode.value === mode) return
  loginMode.value = mode
}

/** 表单提交统一入口：按当前选项卡分发 */
function submit() {
  if (loginMode.value === 'sms') onSmsSubmit()
  else onSubmit()
}

function startCountdown(seconds: number) {
  countdown.value = Math.max(1, Math.floor(seconds) || 60)
  if (countdownTimer) window.clearInterval(countdownTimer)
  countdownTimer = window.setInterval(() => {
    countdown.value -= 1
    if (countdown.value <= 0) {
      countdown.value = 0
      if (countdownTimer) window.clearInterval(countdownTimer)
      countdownTimer = undefined
    }
  }, 1000)
}

/** 获取短信验证码 */
async function onSendCode() {
  if (sending.value || countdown.value > 0) return
  const phone = form.phone.trim()
  if (!PHONE_RE.test(phone)) {
    ElMessage.warning('请输入正确的 11 位手机号')
    return
  }
  sending.value = true
  try {
    const res = await sendSmsCode(phone)
    ElMessage.success('验证码已发送，请注意查收')
    debugCode.value = res.data.debug_code || ''
    localStorage.setItem(STORAGE.phone, phone)
    startCountdown(res.data.resend_in || 60)
  } catch {
    /* 错误提示由 axios 拦截器统一展示 */
  } finally {
    sending.value = false
  }
}

function fillDebugCode() {
  if (debugCode.value) form.code = debugCode.value
}

/** 手机验证码登录 */
async function onSmsSubmit() {
  const phone = form.phone.trim()
  if (!PHONE_RE.test(phone)) {
    ElMessage.warning('请输入正确的 11 位手机号')
    return
  }
  if (form.code.trim().length < 4) {
    ElMessage.warning('请输入收到的验证码')
    return
  }
  smsLoading.value = true
  try {
    const res = await smsLogin(phone, form.code.trim())
    setToken(res.data.token)
    localStorage.setItem(STORAGE.phone, phone)
    ElMessage.success(`欢迎，${res.data.display_name || res.data.username}`)
    router.push((route.query.redirect as string) || '/chat')
  } catch {
    /* 错误提示由 axios 拦截器统一展示 */
  } finally {
    smsLoading.value = false
  }
}

function startSso() {
  window.location.href = '/api/auth/oidc/login'
}

async function onSubmit() {
  const username = form.username.trim()
  if (!username || !form.password) {
    ElMessage.warning('请输入用户名和密码')
    return
  }
  loading.value = true
  try {
    const res = await login(username, form.password, useLdap.value)
    setToken(res.data.token)
    localStorage.setItem(STORAGE.username, username)
    localStorage.setItem(STORAGE.ldap, useLdap.value ? '1' : '0')
    if (remember.value) {
      localStorage.setItem(STORAGE.remember, '1')
      localStorage.setItem(STORAGE.password, encode(form.password))
    } else {
      localStorage.removeItem(STORAGE.remember)
      localStorage.removeItem(STORAGE.password)
    }
    ElMessage.success(`欢迎，${res.data.display_name || res.data.username}`)
    router.push((route.query.redirect as string) || '/chat')
  } catch {
    /* 错误提示由 axios 拦截器统一展示 */
  } finally {
    loading.value = false
  }
}
</script>

<style scoped lang="scss">
/* =========================================================
   LiAgent 登录页：石墨 + 安全橙（Taste graphite-safety-orange）
   深石墨底、单一安全橙强调色、Grotesk 标题 + 等宽数据、零渐变、零玻璃拟态
   ========================================================= */
.login-page {
  --text: #eff0f1;
  --text-soft: #b6b8bc;
  --muted: #8a8f98;
  --line: rgba(255, 255, 255, 0.10);
  --surface: #222427;
  --accent: #ff4a1f;

  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  box-sizing: border-box;
  width: 100%;
  min-height: 100vh;
  min-height: 100dvh;
  padding: clamp(76px, 11vh, 104px) 40px clamp(40px, 7vh, 72px);
  overflow-x: hidden;
  font-family: 'Host Grotesk', 'Geist', 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif;
  color: var(--text);
  background: #18191b;
}

/* =========================================================
   顶部：左侧 Logo + 系统状态
   ========================================================= */
.site-head {
  position: absolute;
  top: 0;
  right: 0;
  left: 0;
  z-index: 20;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 26px 40px;
  border-bottom: 1px solid var(--line);
}

.brand {
  display: flex;
  align-items: center;
  gap: 14px;
}

.brand-mark {
  display: block;
  width: 42px;
  height: 42px;
  border: 1px solid var(--line);
  border-radius: 6px;

  svg,
  img {
    display: block;
    width: 100%;
    height: 100%;
  }

  img {
    border-radius: 6px;
  }
}

.brand-text {
  display: flex;
  flex-direction: column;
}

.brand-word {
  font-family: 'Space Grotesk', 'Host Grotesk', 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif;
  font-size: 20px;
  font-weight: 600;
  letter-spacing: 0.04em;
  color: var(--text);
}

.brand-sub {
  margin-top: 2px;
  font-size: 10px;
  letter-spacing: 0.16em;
  text-transform: uppercase;
  color: var(--muted);
}

.head-meta {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 10px;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  color: var(--muted);
}

.status-dot {
  width: 6px;
  height: 6px;
  background: var(--accent);
  border-radius: 50%;
}

.head-divider {
  width: 1px;
  height: 10px;
  background: var(--line);
}

/* =========================================================
   主体：左叙述 + 右登录卡片
   ========================================================= */
.login-main {
  position: relative;
  z-index: 10;
  display: grid;
  grid-template-columns: minmax(0, 1fr) 420px;
  gap: clamp(48px, 6vw, 96px);
  align-items: center;
  width: 100%;
  max-width: 1120px;
  margin: 0 auto;
}

.intro {
  min-width: 0;
}

.kicker {
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 0 0 26px;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.24em;
  text-transform: uppercase;
  color: var(--text);
}

.kicker-rule {
  flex: none;
  width: 30px;
  height: 1px;
  background: var(--accent);
}

.intro h1 {
  margin: 0 0 24px;
  font-family: 'Space Grotesk', 'Host Grotesk', 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif;
  font-size: clamp(40px, 4.4vw, 56px);
  font-weight: 600;
  line-height: 1.3;
  letter-spacing: 0.02em;
  color: var(--text);
}

.title-accent {
  color: var(--accent);
}

.lead {
  max-width: 520px;
  margin: 0 0 28px;
  font-size: 15px;
  line-height: 1.9;
  color: var(--text-soft);
}

.facts {
  padding: 0;
  margin: 0;
  list-style: none;
  border-top: 1px solid var(--line);
}

.facts li {
  display: grid;
  grid-template-columns: 32px 1fr;
  align-items: start;
  gap: 12px;
  padding: 14px 0;
  border-bottom: 1px solid var(--line);
}

.fact-num {
  font-family: 'Space Grotesk', 'Host Grotesk', 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif;
  font-size: 13px;
  color: var(--muted);
}

.fact-body b {
  display: block;
  margin-bottom: 4px;
  font-size: 14px;
  font-weight: 600;
  color: var(--text);
}

.fact-body p {
  margin: 0;
  font-size: 12.5px;
  line-height: 1.6;
  color: var(--muted);
}

.intro-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  margin-top: 24px;
  font-size: 10px;
  letter-spacing: 0.16em;
  text-transform: uppercase;
  color: var(--muted);
}

.meta-dot {
  width: 3px;
  height: 3px;
  background: var(--muted);
  border-radius: 50%;
}

/* =========================================================
   登录卡片：扁平白卡，1px 边框
   ========================================================= */
.panel {
  position: relative;
  padding: 36px 32px 26px;
  background: #222427;
  border: 1px solid var(--line);
  border-radius: 6px;
}

.panel-head {
  margin-bottom: 28px;
}

.panel-kicker {
  margin: 0 0 10px;
  font-size: 10px;
  letter-spacing: 0.22em;
  text-transform: uppercase;
  color: var(--muted);
}

.panel-head h2 {
  margin: 0 0 6px;
  font-family: 'Space Grotesk', 'Host Grotesk', 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif;
  font-size: 24px;
  font-weight: 600;
  color: var(--text);
}

.panel-sub {
  margin: 0;
  font-size: 12.5px;
  color: var(--muted);
}

/* 登录方式切换 */
.login-tabs {
  display: flex;
  gap: 26px;
  margin: 0 0 25px;
  border-bottom: 1px solid var(--line);
}

.login-tab {
  position: relative;
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 0 0 10px;
  font-family: inherit;
  font-size: 12.5px;
  font-weight: 500;
  color: var(--muted);
  cursor: pointer;
  background: none;
  border: 0;
  transition: color 0.18s ease;

  &:hover {
    color: var(--text-soft);
  }

  &.active {
    font-weight: 600;
    color: var(--text);
  }

  &.active::after {
    content: '';
    position: absolute;
    right: 0;
    bottom: -1px;
    left: 0;
    height: 2px;
    background: var(--accent);
  }
}

.form-panel {
  :deep(.el-form-item) {
    margin-bottom: 20px;
  }
}

/* 输入框 */
.login-input {
  :deep(.el-input__wrapper) {
    height: 46px;
    padding: 0 12px;
    background: #18191b;
    border: 1px solid var(--line);
    border-radius: 6px;
    box-shadow: none;

    &:hover {
      border-color: var(--muted);
    }

    &.is-focus {
      border-color: var(--accent);
      outline: 1px solid var(--accent);
      box-shadow: none;
    }
  }

  :deep(.el-input__inner) {
    font-size: 13.5px;
    color: var(--text);

    &::placeholder {
      color: var(--muted);
    }
  }

  :deep(.el-input__prefix-inner) {
    color: var(--muted);
  }

  :deep(.el-input__password) {
    color: var(--muted);
  }
}

/* 验证码输入框内的「获取验证码」按钮 */
.code-input :deep(.el-input__suffix-inner) {
  padding-left: 12px;
  border-left: 1px solid var(--line);
}

.send-code-btn {
  padding: 0;
  font-family: inherit;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--accent);
  white-space: nowrap;
  cursor: pointer;
  background: none;
  border: 0;

  &:disabled {
    color: var(--muted);
    cursor: not-allowed;
  }
}

/* 未配置短信网关时的调试验证码提示 */
.debug-hint {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 10px;
  margin: 0 0 16px;
  font-size: 11.5px;
  color: var(--text-soft);
  cursor: pointer;
  background: var(--surface);
  border: 1px dashed var(--muted);
  border-radius: 6px;

  b {
    letter-spacing: 1.5px;
  }
}

.sms-btn {
  margin-top: 2px;
}

.login-hint.sms-hint {
  color: var(--muted);
}

/* 选项行 */
.options-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin: 6px 0 26px;

  :deep(.el-checkbox__label) {
    font-size: 12.5px;
    color: var(--text-soft);
  }

  :deep(.el-checkbox__inner) {
    background: #ffffff;
    border: 1px solid var(--muted);
    border-radius: 6px;
  }

  :deep(.el-checkbox__input.is-checked .el-checkbox__inner) {
    background: var(--accent);
    border-color: var(--accent);
  }

  :deep(.el-checkbox__input.is-checked .el-checkbox__inner::after) {
    border-color: #18191b;
  }
}

.options-left {
  display: flex;
  align-items: center;
  gap: 14px;
  min-width: 0;
}

.forgot-hint {
  flex: none;
  font-size: 11.5px;
  color: var(--muted);
}

/* 主按钮：实心墨色 */
.login-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  width: 100%;
  height: 48px;
  font-size: 13.5px;
  font-weight: 600;
  letter-spacing: 0.14em;
  color: #18191b;
  background: var(--accent);
  border: 1px solid var(--accent);
  border-radius: 6px;

  .btn-arrow {
    transition: transform 0.18s ease;
  }

  &:hover {
    background: #ff6a3d;
    border-color: #ff6a3d;

    .btn-arrow {
      transform: translateX(3px);
    }
  }

  &:active {
    background: #e83e10;
    border-color: #e83e10;
  }
}

/* 分隔线 */
.divider {
  display: flex;
  align-items: center;
  gap: 12px;
  margin: 20px 0 16px;
  font-size: 10px;
  letter-spacing: 0.16em;
  text-transform: uppercase;
  color: var(--muted);

  &::before,
  &::after {
    content: '';
    flex: 1;
    height: 1px;
    background: var(--line);
  }
}

/* LDAP / 单点登录按钮 */
.ldap-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  width: 100%;
  height: 42px;
  font-size: 13px;
  font-weight: 500;
  color: var(--text);
  background: transparent;
  border: 1px solid rgba(255, 255, 255, 0.24);
  border-radius: 6px;

  &:hover {
    background: var(--surface);
  }
}

.sso-btn {
  color: var(--text);
  background: transparent;
  border-color: rgba(255, 255, 255, 0.24);

  &:hover {
    background: var(--surface);
  }
}

/* 提示 */
.login-hint {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: 16px 0 0;
  font-size: 11.5px;
  line-height: 1.6;
  color: var(--muted);

  .el-icon {
    flex-shrink: 0;
  }
}

/* 面板底栏 */
.panel-foot {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding-top: 18px;
  margin-top: 26px;
  font-size: 10px;
  letter-spacing: 0.14em;
  color: var(--muted);
  border-top: 1px solid var(--line);
}

/* =========================================================
   页面底栏
   ========================================================= */
.page-foot {
  position: absolute;
  right: 40px;
  bottom: 22px;
  left: 40px;
  z-index: 5;
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 10px;
  letter-spacing: 0.16em;
  color: var(--muted);
}

/* =========================================================
   响应式
   ========================================================= */
@media (width <= 900px) {
  .login-page {
    justify-content: flex-start;
    height: auto;
    min-height: 100dvh;
    padding: 96px 28px 56px;
    overflow-y: auto;
  }

  .login-main {
    grid-template-columns: 1fr;
    gap: 36px;
    width: min(520px, 100%);
  }

  .intro h1 {
    margin-bottom: 18px;
    font-size: 33px;
  }

  .kicker {
    margin-bottom: 18px;
  }

  .lead {
    margin-bottom: 8px;
    font-size: 13.5px;
    line-height: 1.85;
  }

  .site-head {
    padding: 22px 28px;
  }

  .page-foot {
    position: static;
    display: flex;
    width: min(520px, 100%);
    margin-top: 32px;
  }
}

@media (width <= 560px) {
  .login-page {
    padding: 88px 20px 40px;
  }

  .site-head {
    padding: 18px 20px;
  }

  .brand-mark {
    width: 36px;
    height: 36px;
  }

  .brand-word {
    font-size: 18px;
  }

  .head-divider,
  .head-meta span:last-child {
    display: none;
  }

  .intro h1 {
    font-size: 28px;
    line-height: 1.38;
  }

  .panel {
    padding: 26px 20px 20px;
  }

  .options-row {
    align-items: flex-start;
    flex-direction: column;
    gap: 8px;
  }

  .forgot-hint {
    font-size: 11px;
  }

  .page-foot {
    margin-top: 24px;
  }
}
</style>
