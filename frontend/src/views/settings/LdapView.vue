<template>
  <div class="ldap-view">
    <div class="ldap-head">
      <div class="head-text">
        <strong>LDAP 接入</strong>
        <small>对接企业目录服务，开启后登录页可勾选 LDAP 登录</small>
      </div>
      <div class="head-actions">
        <span class="status-chip" :class="ldapForm.enabled ? 'on' : 'off'">
          <i class="status-dot" />
          {{ ldapForm.enabled ? '已启用' : '已停用' }}
        </span>
        <el-button :icon="Refresh" circle :loading="loading" @click="load" />
      </div>
    </div>

    <div class="ldap-card">
      <div class="card-row">
        <div class="card-text">
          <strong>启用 LDAP 登录</strong>
          <small>停用后登录页仍可选择 LDAP，但会提示未启用，本地账号登录不受影响</small>
        </div>
        <el-switch v-model="ldapForm.enabled" />
      </div>
    </div>

    <div class="ldap-card">
      <div class="section-title">目录连接</div>
      <el-form :model="ldapForm" label-width="112px" label-position="left" class="ldap-form">
        <el-form-item label="服务器地址">
          <el-input v-model="ldapForm.server_url" placeholder="ldap://ldap.example.com:389" />
          <div class="field-tip">支持 ldap:// 与 ldaps://，需包含端口（389 / 636）</div>
        </el-form-item>
        <el-form-item label="Bind DN">
          <el-input v-model="ldapForm.bind_dn" placeholder="cn=admin,dc=example,dc=com" />
          <div class="field-tip">服务账号，用于检索用户 DN 与读取目录</div>
        </el-form-item>
        <el-form-item label="Bind 密码">
          <el-input
            v-model="ldapForm.bind_password"
            type="password"
            show-password
            :placeholder="ldapForm.bind_password_set ? '已配置，留空则保持不变' : '请输入服务账号密码'"
          />
        </el-form-item>
        <el-form-item label="Base DN">
          <el-input v-model="ldapForm.base_dn" placeholder="dc=example,dc=com" />
        </el-form-item>
        <el-form-item label="用户检索 OU">
          <el-input
            v-model="ldapForm.user_search_base"
            placeholder="ou=people,dc=example,dc=com"
          />
          <div class="field-tip">按过滤器检索用户时使用；留空则回退到 Base DN</div>
        </el-form-item>
        <div class="form-grid">
          <el-form-item label="用户过滤器">
            <el-input v-model="ldapForm.user_filter" placeholder="(uid={username})" />
            <div class="field-tip">
              含 {username} 时按模板替换，若命中多个用户会自动用 uid / sAMAccountName 收紧；
              只填对象类（如 (objectclass=inetorgperson)）时会自动与 uid / cn 等组合；
              同名账号分布在不同 OU 时按登录密码逐个校验，自动登录到密码匹配的账号
            </div>
          </el-form-item>
          <el-form-item label="超时（秒）">
            <el-input-number v-model="ldapForm.connect_timeout" :min="1" :max="30" controls-position="right" />
          </el-form-item>
        </div>
        <el-form-item label="用户 DN 模板">
          <el-input
            v-model="ldapForm.user_dn_template"
            placeholder="cn={username},ou=people,dc=example,dc=com"
          />
          <div class="field-tip">
            填写后直接按模板绑定用户；留空则按「用户过滤器」在检索 OU 下查找
          </div>
        </el-form-item>
        <el-form-item label="StartTLS">
          <el-switch v-model="ldapForm.use_starttls" />
          <span class="inline-tip">ldap:// 连接可启用 StartTLS 加密</span>
        </el-form-item>
      </el-form>

      <div class="action-row">
        <el-button type="success" :loading="syncingUsers" :icon="Refresh" @click="onSyncUsers">
          同步用户
        </el-button>
        <el-button type="primary" plain :loading="testing" :icon="Connection" @click="onTest">
          连接测试
        </el-button>
        <span class="inline-tip">
          同步会按当前配置的检索 OU 与过滤器拉取目录用户，写入平台用户表
        </span>
      </div>
    </div>

    <div class="ldap-card">
      <div class="section-title">登录策略</div>
      <el-form :model="ldapForm" label-width="112px" label-position="left" class="ldap-form">
        <el-form-item label="自动开通账号">
          <el-switch v-model="ldapForm.auto_create_user" />
          <span class="inline-tip">LDAP 用户首次登录时自动创建平台账号</span>
        </el-form-item>
        <el-form-item label="默认角色">
          <el-select
            v-model="ldapForm.default_role_id"
            placeholder="新用户默认分配的角色"
            clearable
            style="width: 320px"
          >
            <el-option
              v-for="role in roles"
              :key="role.id"
              :label="role.name"
              :value="role.id"
            >
              <span>{{ role.name }}</span>
              <span class="role-option-desc">{{ role.description }}</span>
            </el-option>
          </el-select>
        </el-form-item>
      </el-form>
    </div>

    <div class="footer-bar">
      <span class="save-tip">
        <el-icon :size="13"><InfoFilled /></el-icon>
        保存后立即生效；密码仅存于后端数据库，不回传明文
      </span>
      <el-button type="primary" :loading="saving" @click="onSave">保存配置</el-button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { Connection, InfoFilled, Refresh } from '@element-plus/icons-vue'
import { getLdapConfig, saveLdapConfig, syncLdapUsers, testLdap } from '@/api/ldap'
import { listRoles } from '@/api/rbac'
import type { Role } from '@/api/rbac'

const ldapForm = ref({
  enabled: true,
  server_url: '',
  bind_dn: '',
  bind_password: '',
  bind_password_set: false,
  base_dn: '',
  user_search_base: '',
  user_filter: '(cn={username})',
  user_dn_template: '',
  use_starttls: false,
  connect_timeout: 5,
  default_role_id: null as string | null,
  auto_create_user: true
})

const roles = ref<Role[]>([])
const loading = ref(false)
const saving = ref(false)
const testing = ref(false)
const syncingUsers = ref(false)

onMounted(async () => {
  await load()
  try {
    const res = await listRoles()
    roles.value = res.data
  } catch {
    /* 无角色读取权限时保持为空 */
  }
})

async function load() {
  loading.value = true
  try {
    const res = await getLdapConfig()
    Object.assign(ldapForm.value, res.data)
  } finally {
    loading.value = false
  }
}

async function onSave() {
  if (!ldapForm.value.server_url.trim()) {
    ElMessage.warning('请填写 LDAP 服务器地址')
    return
  }
  saving.value = true
  try {
    const res = await saveLdapConfig({ ...ldapForm.value })
    Object.assign(ldapForm.value, res.data)
    ElMessage.success('LDAP 配置已保存')
  } finally {
    saving.value = false
  }
}

async function onTest() {
  testing.value = true
  try {
    const res = await testLdap({ ...ldapForm.value })
    if (res.data.ok) {
      ElMessage.success(res.data.message)
    } else {
      ElMessage.error(res.data.message)
    }
  } catch (err: any) {
    ElMessage.error(err?.response?.data?.detail || err?.message || '连接测试失败')
  } finally {
    testing.value = false
  }
}

async function onSyncUsers() {
  syncingUsers.value = true
  try {
    const res = await syncLdapUsers({ limit: 1000 })
    const r = res.data
    ElMessage.success(`同步完成：新建 ${r.created} · 更新 ${r.updated} · 跳过 ${r.skipped}`)
  } catch (err: any) {
    ElMessage.error(err?.response?.data?.detail || err?.message || '同步失败')
  } finally {
    syncingUsers.value = false
  }
}
</script>

<style scoped lang="scss">
.ldap-view {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 18px 20px;
}

.ldap-head {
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

.ldap-card {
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
    color: var(--app-text-3);
  }
}

.section-title {
  padding-bottom: 8px;
  margin-bottom: 12px;
  font-size: 12px;
  font-weight: 700;
  color: var(--app-text-2);
  border-bottom: 1px dashed var(--app-border);
}

.ldap-form {
  :deep(.el-form-item) {
    margin-bottom: 14px;
  }

  :deep(.el-form-item__label) {
    font-size: 12.5px;
    color: var(--app-text-2);
  }
}

.form-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 16px;

  :deep(.el-input-number) {
    width: 100%;
  }
}

.field-tip {
  margin-top: 4px;
  font-size: 11px;
  line-height: 1.5;
  color: var(--app-text-3);
}

.inline-tip {
  margin-left: 10px;
  font-size: 11.5px;
  color: var(--app-text-3);
}

.role-option-desc {
  float: right;
  margin-left: 12px;
  font-size: 11px;
  color: var(--app-text-3);
}

.action-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  padding-top: 12px;
  border-top: 1px dashed var(--app-border);
}

.footer-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 4px 2px 8px;
}

.save-tip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 11.5px;
  color: var(--app-text-3);
}
</style>
