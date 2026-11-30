<template>
  <div class="oidc-view">
    <div class="view-head">
      <div class="head-text">
        <strong>OIDC / Keycloak 设置</strong>
        <small>对接标准 OIDC Provider（Keycloak 直连），开启后登录页出现单点登录入口</small>
      </div>
      <div class="head-actions">
        <span class="status-chip" :class="oidcForm.enabled ? 'on' : 'off'">
          <i class="status-dot" />
          {{ oidcForm.enabled ? '已启用' : '已停用' }}
        </span>
        <el-button :icon="Refresh" circle :loading="loading" @click="load" />
      </div>
    </div>

    <div class="oidc-card">
      <div class="card-row">
        <div class="card-text">
          <strong>启用 OIDC / Keycloak 单点登录</strong>
          <small>OIDC / Keycloak 与 LDAP 只能启用一种外部认证入口。</small>
        </div>
        <el-switch v-model="oidcForm.enabled" />
      </div>
    </div>

    <div class="oidc-card">
      <el-form :model="oidcForm" label-position="top" class="oidc-form">
        <div class="form-grid">
          <el-form-item label="Issuer URL">
            <el-input
              v-model="oidcForm.issuer_url"
              placeholder="https://keycloak.example.com/realms/master"
            />
          </el-form-item>
          <el-form-item label="回调地址">
            <el-input
              v-model="oidcForm.redirect_uri"
              placeholder="https://aiops.example.com/api/auth/oidc/callback"
            />
          </el-form-item>

          <el-form-item label="Client ID">
            <el-input v-model="oidcForm.client_id" placeholder="ops" />
          </el-form-item>
          <el-form-item label="Client Secret">
            <el-input
              v-model="oidcForm.client_secret"
              type="password"
              show-password
              :placeholder="oidcForm.client_secret_set ? '留空不修改' : '留空不修改'"
            />
          </el-form-item>

          <el-form-item label="Scope">
            <el-input v-model="oidcForm.scope" placeholder="openid profile email" />
          </el-form-item>
          <el-form-item label="退出登录地址">
            <el-input
              v-model="oidcForm.logout_url"
              placeholder="https://keycloak.example.com/realms/master/protocol/openid-connect/logout"
            />
          </el-form-item>

          <el-form-item label="用户名字段">
            <el-input v-model="oidcForm.username_claim" placeholder="preferred_username" />
          </el-form-item>
          <el-form-item label="显示名字段">
            <el-input v-model="oidcForm.display_name_claim" placeholder="name" />
          </el-form-item>

          <el-form-item label="登录按钮文案">
            <el-input v-model="oidcForm.login_button_text" placeholder="一键单点登录" />
          </el-form-item>
        </div>
      </el-form>

      <div class="form-foot">
        Keycloak 直接使用 OIDC 配置即可，Issuer 通常为：Keycloak 地址 + /realms/Realm。
      </div>
    </div>

    <div class="footer-bar">
      <span class="save-tip">
        <el-icon :size="13"><InfoFilled /></el-icon>
        Client Secret 仅存于后端数据库，不回传明文；保存后立即生效
      </span>
      <el-button type="primary" :loading="saving" @click="onSave">保存配置</el-button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { InfoFilled, Refresh } from '@element-plus/icons-vue'
import { getOidcConfig, saveOidcConfig } from '@/api/oidc'
import type { OidcConfig } from '@/api/oidc'

const oidcForm = ref<OidcConfig>({
  enabled: false,
  issuer_url: '',
  logout_url: '',
  client_id: '',
  client_secret: '',
  client_secret_set: false,
  redirect_uri: '',
  scope: 'openid profile email',
  username_claim: 'preferred_username',
  display_name_claim: 'name',
  login_button_text: '一键单点登录'
})

const loading = ref(false)
const saving = ref(false)

onMounted(load)

async function load() {
  loading.value = true
  try {
    const res = await getOidcConfig()
    Object.assign(oidcForm.value, res.data)
  } finally {
    loading.value = false
  }
}

async function onSave() {
  if (oidcForm.value.enabled) {
    if (!oidcForm.value.issuer_url.trim()) {
      ElMessage.warning('启用 OIDC 时需要填写 Issuer URL')
      return
    }
    if (!oidcForm.value.client_id.trim()) {
      ElMessage.warning('请填写 Client ID')
      return
    }
  }
  saving.value = true
  try {
    const res = await saveOidcConfig({ ...oidcForm.value })
    Object.assign(oidcForm.value, res.data)
    ElMessage.success('OIDC 配置已保存')
  } finally {
    saving.value = false
  }
}
</script>

<style scoped lang="scss">
.oidc-view {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 18px 20px;
}

.view-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;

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

  .status-dot {
    width: 6px;
    height: 6px;
    background: currentColor;
    border-radius: 50%;
  }
}

.oidc-card {
  padding: 14px 16px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-sm);
}

.card-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;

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
      color: var(--app-text-3);
    }
  }
}

.oidc-form {
  :deep(.el-form-item) {
    margin-bottom: 16px;
  }

  :deep(.el-form-item__label) {
    padding-bottom: 4px;
    font-size: 12.5px;
    color: var(--app-text-2);
  }
}

.form-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 16px;
}

.form-foot {
  padding-top: 10px;
  font-size: 11.5px;
  color: var(--app-text-3);
  border-top: 1px dashed var(--app-border);
}

.footer-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 4px 2px 8px;

  .save-tip {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    font-size: 11.5px;
    color: var(--app-text-3);
  }
}
</style>
