<template>
  <div class="sms-view">
    <div class="sms-head">
      <div class="head-text">
        <strong>短信平台</strong>
        <small>配置手机验证码登录对接的短信服务商（华为云 / 阿里云 / 自定义网关）</small>
      </div>
      <div class="head-actions">
        <span class="status-chip" :class="statusClass">
          <i class="status-dot" />
          {{ statusText }}
        </span>
        <el-button :icon="Refresh" circle :loading="loading" @click="load" />
      </div>
    </div>

    <div class="sms-card">
      <div class="card-row">
        <div class="card-text">
          <strong>启用手机验证码登录</strong>
          <small>开启后登录页展示「手机验证码」选项卡；关闭后仅保留配置，本地账号登录不受影响</small>
        </div>
        <el-switch v-model="form.enabled" />
      </div>
    </div>

    <div class="sms-card">
      <div class="section-title">对接平台</div>
      <div class="provider-select-row">
        <el-select
          v-model="form.provider"
          class="provider-select"
          popper-class="sms-provider-popper"
          @change="selectProvider"
        >
          <el-option
            v-for="item in providers"
            :key="item.provider"
            :label="item.label"
            :value="item.provider"
          >
            <div class="provider-option">
              <span class="provider-option-icon">
                <el-icon :size="15"><component :is="PROVIDER_ICONS[item.provider]" /></el-icon>
              </span>
              <strong>{{ item.label }}</strong>
              <small>{{ item.description }}</small>
            </div>
          </el-option>
        </el-select>
        <span class="provider-hint">{{ currentDescription }}</span>
      </div>
    </div>

    <div class="sms-card">
      <div class="section-title">通道配置</div>

      <div v-if="form.provider === 'debug'" class="provider-tip">
        <el-icon :size="14"><InfoFilled /></el-icon>
        当前为调试模式：不发送真实短信，验证码会写入后端日志，并在登录页提示给内网自测使用。
      </div>

      <el-form
        v-else
        :model="form"
        label-width="128px"
        label-position="left"
        class="sms-form"
      >
        <template v-if="form.provider === 'webhook'">
          <el-form-item label="网关地址">
            <el-input v-model="form.webhook_url" placeholder="https://sms.example.com/send" />
            <div class="field-tip">平台会 POST {"phone","code","ttl"} 到该地址，返回 2xx 视为发送成功</div>
          </el-form-item>
          <el-form-item label="鉴权 Token">
            <el-input
              v-model="form.webhook_token"
              type="password"
              show-password
              placeholder="可选，作为 X-Auth-Token 请求头"
            />
          </el-form-item>
        </template>

        <template v-if="form.provider === 'huawei'">
          <div class="form-grid">
            <el-form-item label="AppKey">
              <el-input v-model="form.huawei_app_key" placeholder="华为云短信应用 AppKey" />
            </el-form-item>
            <el-form-item label="AppSecret">
              <el-input
                v-model="form.huawei_app_secret"
                type="password"
                show-password
                :placeholder="secretPlaceholder(form.huawei_app_secret, '华为云短信应用 AppSecret')"
              />
            </el-form-item>
          </div>
          <el-form-item label="接口地址">
            <el-input
              v-model="form.huawei_app_url"
              placeholder="https://smsapi.cn-north-4.myhuaweicloud.com:443/sms/batchSendSms/v1"
            />
            <div class="field-tip">不同区域的接入地址不同，请与控制台「应用管理」中的地址保持一致</div>
          </el-form-item>
          <div class="form-grid">
            <el-form-item label="短信签名">
              <el-input v-model="form.huawei_signature" placeholder="签名名称，例如：Example" />
            </el-form-item>
            <el-form-item label="通道号">
              <el-input v-model="form.huawei_sender" placeholder="国内短信通道号，例如：1069xxxxxxxx" />
            </el-form-item>
          </div>
          <el-form-item label="模板 ID">
            <el-input v-model="form.huawei_template_id" placeholder="验证码模板 ID" />
          </el-form-item>
        </template>

        <template v-if="form.provider === 'aliyun'">
          <el-form-item label="AccessKey ID">
            <el-input v-model="form.aliyun_access_key_id" placeholder="LTAI..." />
          </el-form-item>
          <el-form-item label="AccessKey Secret">
            <el-input
              v-model="form.aliyun_access_key_secret"
              type="password"
              show-password
              :placeholder="secretPlaceholder(form.aliyun_access_key_secret, '阿里云 AccessKey Secret')"
            />
          </el-form-item>
          <div class="form-grid">
            <el-form-item label="短信签名">
              <el-input v-model="form.aliyun_sign_name" placeholder="签名名称，例如：Example" />
            </el-form-item>
            <el-form-item label="模板 Code">
              <el-input v-model="form.aliyun_template_code" placeholder="SMS_123456789" />
            </el-form-item>
          </div>
          <el-form-item label="地域">
            <el-input v-model="form.aliyun_region" placeholder="cn-hangzhou" />
          </el-form-item>
        </template>

        <div class="form-grid">
          <el-form-item label="模板变量名">
            <el-input v-model="form.template_param" placeholder="code" />
            <div class="field-tip">验证码在短信模板中的变量名，通常为 code</div>
          </el-form-item>
          <el-form-item label="有效期（秒）">
            <el-input-number
              v-model="form.code_ttl_sec"
              :min="30"
              :max="1800"
              :step="30"
              controls-position="right"
            />
          </el-form-item>
          <el-form-item label="重发间隔（秒）">
            <el-input-number
              v-model="form.resend_sec"
              :min="10"
              :max="600"
              :step="10"
              controls-position="right"
            />
          </el-form-item>
        </div>
      </el-form>

      <div v-if="form.provider === 'webhook' || form.provider === 'huawei' || form.provider === 'aliyun'" class="inline-tip-row">
        <el-icon :size="13"><InfoFilled /></el-icon>
        密钥仅保存在服务端，读取时只显示掩码；留空或回传掩码表示不修改
      </div>
    </div>

    <div class="sms-card">
      <div class="card-row">
        <div class="card-text">
          <strong>测试发送</strong>
          <small>用当前配置发送一条测试短信（固定验证码 123456），不会影响登录验证码</small>
        </div>
        <div class="test-row">
          <el-input
            v-model="testPhone"
            class="test-phone"
            placeholder="接收测试短信的手机号"
            maxlength="11"
            clearable
            @keyup.enter="onTest"
          />
          <el-button type="primary" plain :icon="Promotion" :loading="testing" @click="onTest">
            发送测试
          </el-button>
        </div>
      </div>

      <div v-if="testResult" class="test-result" :class="{ failed: !testResult.delivered }">
        <span class="test-state">
          <el-icon><CircleCheck v-if="testResult.delivered" /><WarningFilled v-else /></el-icon>
          {{ testResult.delivered ? '发送成功' : '调试模式' }}
        </span>
        <span>{{ testResult.message }}</span>
        <span v-if="testResult.debug_code" class="debug-code">
          测试验证码 <b>{{ testResult.debug_code }}</b>
        </span>
      </div>
    </div>

    <div class="footer-bar">
      <span class="save-tip">
        <el-icon :size="13"><InfoFilled /></el-icon>
        保存后立即生效；登录页的「手机验证码」选项卡随开关同步显示或隐藏
      </span>
      <el-button type="primary" :loading="saving" @click="onSave">保存配置</el-button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, type Component } from 'vue'
import { ElMessage } from 'element-plus'
import {
  CircleCheck,
  Cloudy,
  Connection,
  InfoFilled,
  Platform,
  Promotion,
  Refresh,
  Tools,
  WarningFilled
} from '@element-plus/icons-vue'
import { getSmsConfig, listSmsProviders, testSmsChannel, updateSmsConfig } from '@/api/sms'
import type { SmsConfig, SmsProvider, SmsProviderMeta, SmsTestResult } from '@/types'

const PROVIDER_ICONS: Record<SmsProvider, Component> = {
  debug: Tools,
  webhook: Connection,
  huawei: Cloudy,
  aliyun: Platform
}

const form = ref<SmsConfig>({
  enabled: false,
  provider: 'debug',
  code_ttl_sec: 300,
  resend_sec: 60,
  template_param: 'code',
  webhook_url: '',
  webhook_token: '',
  huawei_app_key: '',
  huawei_app_secret: '',
  huawei_app_url: '',
  huawei_sender: '',
  huawei_signature: '',
  huawei_template_id: '',
  aliyun_access_key_id: '',
  aliyun_access_key_secret: '',
  aliyun_region: 'cn-hangzhou',
  aliyun_sign_name: '',
  aliyun_template_code: ''
})

const providers = ref<SmsProviderMeta[]>([])
const testPhone = ref('')
const testResult = ref<SmsTestResult | null>(null)
const loading = ref(false)
const saving = ref(false)
const testing = ref(false)

const currentLabel = computed(
  () => providers.value.find((item) => item.provider === form.value.provider)?.label || form.value.provider
)
const currentDescription = computed(
  () => providers.value.find((item) => item.provider === form.value.provider)?.description || ''
)

const statusClass = computed(() => (form.value.enabled ? 'on' : 'off'))
const statusText = computed(() =>
  form.value.enabled ? `已启用 · ${currentLabel.value}` : '未启用'
)

function secretPlaceholder(value: string, hint: string) {
  return value ? `已保存：${value}（留空表示不修改）` : hint
}

onMounted(async () => {
  await load()
})

async function load() {
  loading.value = true
  try {
    const [configRes, providerRes] = await Promise.all([getSmsConfig(), listSmsProviders()])
    form.value = { ...configRes.data }
    providers.value = providerRes.data
  } catch {
    /* 错误已由请求拦截器提示 */
  } finally {
    loading.value = false
  }
}

function selectProvider(provider: SmsProvider) {
  if (form.value.provider === provider) return
  form.value.provider = provider
  testResult.value = null
}

async function onSave() {
  if (form.value.provider === 'webhook' && !form.value.webhook_url.trim()) {
    ElMessage.warning('请填写短信网关地址')
    return
  }
  if (form.value.provider === 'huawei') {
    if (!form.value.huawei_app_key.trim() || !form.value.huawei_sender.trim() || !form.value.huawei_template_id.trim()) {
      ElMessage.warning('请补全华为云 AppKey、通道号与模板 ID')
      return
    }
  }
  if (form.value.provider === 'aliyun') {
    if (!form.value.aliyun_access_key_id.trim() || !form.value.aliyun_sign_name.trim() || !form.value.aliyun_template_code.trim()) {
      ElMessage.warning('请补全阿里云 AccessKey ID、短信签名与模板 Code')
      return
    }
  }
  saving.value = true
  try {
    const res = await updateSmsConfig({ ...form.value })
    form.value = { ...res.data }
    ElMessage.success('短信平台配置已保存')
  } catch (err: any) {
    ElMessage.error(err?.response?.data?.detail || err?.message || '保存失败')
  } finally {
    saving.value = false
  }
}

async function onTest() {
  const phone = testPhone.value.trim()
  if (!/^1[3-9]\d{9}$/.test(phone)) {
    ElMessage.warning('请输入正确的 11 位手机号')
    return
  }
  testing.value = true
  try {
    const res = await testSmsChannel(phone, { ...form.value })
    testResult.value = res.data
    if (res.data.delivered) {
      ElMessage.success(res.data.message)
    }
  } catch (err: any) {
    testResult.value = null
    ElMessage.error(err?.response?.data?.detail || err?.message || '测试发送失败')
  } finally {
    testing.value = false
  }
}
</script>

<style scoped lang="scss">
.sms-view {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 18px 20px;
}

.sms-head {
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

.status-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 10px;
  font-size: 11.5px;
  border-radius: 999px;

  &.on {
    color: #15803d;
    background: rgb(34 197 94 / 12%);
  }

  &.off {
    color: var(--app-text-3);
    background: var(--app-surface-soft);
  }
}

.status-dot {
  width: 6px;
  height: 6px;
  background: currentColor;
  border-radius: 50%;
}

.sms-card {
  padding: 14px 16px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius);
}

.card-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
}

.card-text {
  display: flex;
  flex-direction: column;
  gap: 3px;

  strong {
    font-size: 13px;
    color: var(--app-text-1);
  }

  small {
    font-size: 11.5px;
    line-height: 1.5;
    color: var(--app-text-3);
  }
}

.section-title {
  margin-bottom: 12px;
  font-size: 12px;
  font-weight: 600;
  color: var(--app-text-3);
  letter-spacing: 0.4px;
}

.provider-select-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
}

.provider-select {
  width: 320px;

  :deep(.el-select__wrapper) {
    min-height: 38px;
  }
}

.provider-hint {
  flex: 1;
  min-width: 220px;
  font-size: 11.5px;
  line-height: 1.6;
  color: var(--app-text-3);
}

.provider-option {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 2px 0;
}

.provider-option-icon {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  color: var(--app-primary);
  background: var(--app-primary-soft);
  border-radius: 7px;
}

.provider-option strong {
  font-size: 12.5px;
  color: var(--app-text-1);
}

.provider-option small {
  flex: 1;
  overflow: hidden;
  font-size: 11px;
  color: var(--app-text-3);
  white-space: nowrap;
  text-overflow: ellipsis;
}

.provider-tip {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 10px 12px;
  font-size: 11.5px;
  line-height: 1.6;
  color: #18191b;
  background: rgb(59 130 246 / 10%);
  border-radius: var(--app-radius-sm);
}

.sms-form {
  :deep(.el-form-item) {
    margin-bottom: 14px;
  }

  :deep(.el-form-item__label) {
    font-size: 12px;
    color: var(--app-text-2);
  }
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0 16px;

  &:has(.el-form-item:nth-child(2):last-child) {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

.field-tip {
  margin-top: 4px;
  font-size: 11px;
  line-height: 1.5;
  color: var(--app-text-3);
}

.inline-tip-row {
  display: flex;
  align-items: center;
  gap: 5px;
  margin-top: 2px;
  font-size: 11px;
  color: var(--app-text-3);
}

.test-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.test-phone {
  width: 220px;
}

.test-result {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  padding: 10px 12px;
  margin-top: 12px;
  font-size: 11.5px;
  color: #15803d;
  background: rgb(34 197 94 / 10%);
  border-radius: var(--app-radius-sm);

  &.failed {
    color: #b45309;
    background: rgb(247 247 244 / 10%);
  }
}

.test-state {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-weight: 600;
}

.debug-code {
  b {
    padding: 1px 8px;
    margin-left: 4px;
    font-family: var(--app-font-mono, ui-monospace, monospace);
    letter-spacing: 1px;
    background: var(--app-surface);
    border-radius: 6px;
  }
}

.footer-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 2px 2px 6px;
}

.save-tip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 11.5px;
  color: var(--app-text-3);
}

@media (max-width: 1080px) {
  .form-grid,
  .form-grid:has(.el-form-item:nth-child(2):last-child) {
    grid-template-columns: 1fr;
  }
}

/* 下拉面板挂载在 body 下，需用全局样式调整选项高度 */
:global(.sms-provider-popper .el-select-dropdown__item) {
  height: auto;
  min-height: 40px;
  padding: 6px 12px;
  line-height: 1.5;
}
</style>
