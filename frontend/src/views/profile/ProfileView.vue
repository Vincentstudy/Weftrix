<template>
  <div class="page-container profile-view">
    <div class="page-header">
      <div class="title-wrap">
        <h2>个人中心</h2>
        <span class="subtitle">查看账号与权限，创建访问令牌调用平台接口或 MCP Server</span>
      </div>
      <el-button :icon="Refresh" :loading="loading" @click="loadAll">刷新</el-button>
    </div>

    <!-- 账号信息 -->
    <section class="page-card account-card">
      <div class="avatar">{{ initial }}</div>
      <div class="account-main">
        <div class="account-name">
          {{ me?.display_name || me?.username || '—' }}
          <el-tag v-if="me?.is_superuser" size="small" type="warning" effect="light">超级管理员</el-tag>
        </div>
        <div class="account-meta">
          <span>账号 {{ me?.username || '—' }}</span>
          <span>认证来源 {{ authSourceLabel }}</span>
        </div>
        <div class="role-tags">
          <el-tag v-for="role in me?.roles || []" :key="role" size="small" effect="plain">
            {{ role }}
          </el-tag>
          <span v-if="!(me?.roles || []).length" class="muted">未分配角色</span>
        </div>
      </div>
      <div class="account-stats">
        <div class="stat">
          <b>{{ grantedCount }}</b>
          <span>已授权限</span>
        </div>
        <div class="stat">
          <b>{{ activeTokenCount }}</b>
          <span>可用令牌</span>
        </div>
      </div>
    </section>

    <div class="profile-grid">
      <!-- 权限清单 -->
      <section class="page-card perm-card">
        <div class="card-head">
          <div class="card-title">
            <el-icon><Lock /></el-icon>
            我的权限
          </div>
          <span class="muted">共 {{ grantedCount }} 项</span>
        </div>
        <p v-if="me?.is_superuser" class="super-hint">
          当前账号为超级管理员，拥有平台全部权限；令牌仍只能勾选下方列出的权限范围。
        </p>

        <div v-for="group in grantedGroups" :key="group.module" class="perm-block">
          <div class="perm-module">{{ group.module }}</div>
          <div class="perm-list">
            <div v-for="item in group.items" :key="item.code" class="perm-item">
              <span class="perm-label">{{ item.label }}</span>
              <code class="perm-code">{{ item.code }}</code>
              <span class="perm-desc">{{ item.description }}</span>
            </div>
          </div>
        </div>

        <el-empty
          v-if="!grantedGroups.length"
          description="当前账号暂无任何权限，请联系管理员分配角色"
          :image-size="70"
        />
      </section>

      <!-- 访问令牌 -->
      <section class="page-card token-card">
        <div class="card-head">
          <div class="card-title">
            <el-icon><Key /></el-icon>
            访问令牌
          </div>
          <el-button type="primary" size="small" :icon="Plus" @click="openCreate">新建令牌</el-button>
        </div>
        <p class="token-tip">
          令牌自动继承你的账号权限（由管理员授权决定），可代替登录态调用平台 REST 接口与 MCP Server。
        </p>

        <div v-if="tokens.length" class="token-list">
          <article
            v-for="item in tokens"
            :key="item.id"
            class="token-item"
            :class="{ 'is-off': !item.enabled || isExpired(item) }"
          >
            <div class="token-row">
              <strong>{{ item.name || '未命名令牌' }}</strong>
              <el-tag size="small" :type="stateOf(item).type" effect="light">
                {{ stateOf(item).label }}
              </el-tag>
            </div>
            <code class="token-prefix">{{ item.token_prefix }}…</code>
            <div class="token-perms">
              <template v-if="item.permissions.length">
                <el-tag
                  v-for="code in item.permissions.slice(0, 3)"
                  :key="code"
                  size="small"
                  effect="plain"
                >
                  {{ code }}
                </el-tag>
                <span v-if="item.permissions.length > 3" class="muted">
                  等 {{ item.permissions.length }} 项
                </span>
              </template>
              <el-tag v-else size="small" effect="plain">跟随账号权限</el-tag>
            </div>
            <div class="token-meta">
              <span>创建 {{ fmt(item.created_at) }}</span>
              <span>过期 {{ item.expires_at ? fmt(item.expires_at) : '长期有效' }}</span>
              <span>最近使用 {{ item.last_used_at ? fmt(item.last_used_at) : '从未' }}</span>
            </div>
            <div v-if="item.enabled" class="token-actions">
              <el-button link type="danger" size="small" @click="revoke(item)">撤销</el-button>
            </div>
          </article>
        </div>

        <div v-else class="token-empty">
          <span>还没有访问令牌</span>
          <small>点击右上角「新建令牌」，按需勾选权限后即可生成。</small>
        </div>

        <div class="usage-box">
          <div class="usage-title">如何使用</div>
          <div class="usage-line">
            <span>REST API</span>
            <code>Authorization: Bearer &lt;令牌&gt;</code>
          </div>
          <div class="usage-line">
            <span>MCP 地址</span>
            <code>&lt;平台地址&gt;/platform/mcp</code>
          </div>
          <div class="usage-line">
            <span>MCP 鉴权</span>
            <code>Authorization: Bearer &lt;令牌&gt; 或 X-MCP-Token</code>
          </div>
        </div>
      </section>
    </div>

    <!-- 新建令牌 -->
    <el-dialog
      v-model="dialogVisible"
      :title="createdToken ? '令牌已创建，请立即保存' : '新建访问令牌'"
      width="720px"
      align-center
      :close-on-click-modal="false"
      @closed="resetDialog"
    >
      <template v-if="!createdToken">
        <el-form label-width="84px">
          <el-form-item label="令牌名称" required>
            <el-input
              v-model="form.name"
              maxlength="64"
              show-word-limit
              placeholder="如：运维平台对接 / Claude 客户端"
            />
          </el-form-item>
          <el-form-item label="有效期">
            <el-select v-model="form.expires_in_days" class="expiry-select">
              <el-option
                v-for="opt in expiryOptions"
                :key="opt.value"
                :label="opt.label"
                :value="opt.value"
              />
            </el-select>
          </el-form-item>
        </el-form>
        <p class="form-tip">
          令牌权限跟随你的账号权限（由管理员授权），无需在此单独选择；权限调整后令牌即时生效。
        </p>
      </template>

      <div v-else class="token-result">
        <el-alert
          type="warning"
          :closable="false"
          show-icon
          title="令牌明文仅显示这一次，关闭后无法再次查看"
          description="请立即复制并妥善保存；如需更换，请撤销后重新创建。"
        />
        <div class="token-secret">
          <code>{{ createdToken }}</code>
          <el-button :icon="CopyDocument" @click="copyToken">复制</el-button>
        </div>
        <div class="token-result-perms">
          <span class="muted">权限范围</span>
          <el-tag v-if="!createdPerms.length" size="small" effect="plain">跟随账号权限</el-tag>
          <el-tag v-for="code in createdPerms" :key="code" size="small" effect="plain">
            {{ code }}
          </el-tag>
        </div>
      </div>

      <template #footer>
        <el-button @click="dialogVisible = false">{{ createdToken ? '完成' : '取消' }}</el-button>
        <el-button v-if="!createdToken" type="primary" :loading="creating" @click="submitCreate">
          创建令牌
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { CopyDocument, Key, Lock, Plus, Refresh } from '@element-plus/icons-vue'
import {
  createMyToken,
  fetchMe,
  fetchPermissionCatalog,
  listMyTokens,
  revokeMyToken,
  type MeResult,
  type UserToken,
  type UserTokenPayload
} from '@/api/auth'
import type { PermissionGroup } from '@/api/rbac'

interface GrantGroup {
  module: string
  items: PermissionGroup['items']
}

const me = ref<MeResult | null>(null)
const catalog = ref<PermissionGroup[]>([])
const tokens = ref<UserToken[]>([])
const loading = ref(false)
const creating = ref(false)
const dialogVisible = ref(false)
const createdToken = ref('')
const createdPerms = ref<string[]>([])

const form = reactive<UserTokenPayload>({
  name: '',
  permissions: [],
  expires_in_days: 0
})

const expiryOptions = [
  { value: 0, label: '长期有效' },
  { value: 7, label: '7 天' },
  { value: 30, label: '30 天' },
  { value: 90, label: '90 天' },
  { value: 180, label: '180 天' },
  { value: 365, label: '365 天' }
]

const initial = computed(() => (me.value?.display_name || me.value?.username || 'A').slice(0, 1).toUpperCase())
const isSuper = computed(() => Boolean(me.value?.is_superuser))
const ownedCodes = computed(() => {
  const set = new Set<string>()
  for (const code of me.value?.permissions || []) {
    set.add(code.split(':')[0])
  }
  return set
})
const authSourceLabel = computed(() => {
  const source = me.value?.auth_source || 'local'
  return source === 'ldap' ? 'LDAP' : source === 'oidc' ? 'OIDC' : '本地账号'
})

/** 只保留本人已拥有的权限分组，用于展示与令牌范围勾选 */
const grantedGroups = computed<GrantGroup[]>(() =>
  catalog.value
    .map((group) => ({
      module: group.module,
      items: group.items.filter((item) => isSuper.value || ownedCodes.value.has(item.code))
    }))
    .filter((group) => group.items.length > 0)
)

const grantedCount = computed(() =>
  grantedGroups.value.reduce((sum, group) => sum + group.items.length, 0)
)
const activeTokenCount = computed(
  () => tokens.value.filter((item) => item.enabled && !isExpired(item)).length
)

async function loadAll() {
  loading.value = true
  try {
    const [meRes, catalogRes, tokenRes] = await Promise.all([
      fetchMe(),
      fetchPermissionCatalog(),
      listMyTokens()
    ])
    me.value = meRes.data
    catalog.value = catalogRes.data
    tokens.value = tokenRes.data
  } catch {
    /* 401 由请求拦截器统一处理 */
  } finally {
    loading.value = false
  }
}

async function loadTokens() {
  try {
    tokens.value = (await listMyTokens()).data
  } catch {
    /* 统一拦截 */
  }
}

function isExpired(item: UserToken): boolean {
  return Boolean(item.expires_at && new Date(item.expires_at).getTime() <= Date.now())
}

function stateOf(item: UserToken): { label: string; type: 'success' | 'info' | 'danger' } {
  if (!item.enabled) return { label: '已撤销', type: 'info' }
  if (isExpired(item)) return { label: '已过期', type: 'danger' }
  return { label: '生效中', type: 'success' }
}

function fmt(value: string | null): string {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '—'
  return date.toLocaleString('zh-CN', { hour12: false })
}

function openCreate() {
  createdToken.value = ''
  createdPerms.value = []
  form.name = ''
  form.permissions = []
  form.expires_in_days = 0
  dialogVisible.value = true
}

function resetDialog() {
  createdToken.value = ''
  createdPerms.value = []
}

async function submitCreate() {
  const name = form.name.trim()
  if (!name) {
    ElMessage.warning('请输入令牌名称')
    return
  }
  creating.value = true
  try {
    const res = await createMyToken({
      name,
      // 权限跟随账号（管理员授权），无需在此指定
      permissions: [],
      expires_in_days: form.expires_in_days
    })
    createdToken.value = res.data.token
    createdPerms.value = res.data.item.permissions
    ElMessage.success('令牌创建成功，请立即复制保存')
    await loadTokens()
  } catch {
    /* 错误信息由拦截器提示 */
  } finally {
    creating.value = false
  }
}

async function copyToken() {
  const text = createdToken.value
  try {
    await navigator.clipboard.writeText(text)
    ElMessage.success('令牌已复制到剪贴板')
    return
  } catch {
    /* 低版本浏览器 / 非安全上下文回退到 execCommand */
  }
  const textarea = document.createElement('textarea')
  textarea.value = text
  textarea.style.position = 'fixed'
  textarea.style.opacity = '0'
  document.body.appendChild(textarea)
  textarea.select()
  const ok = document.execCommand('copy')
  document.body.removeChild(textarea)
  if (ok) ElMessage.success('令牌已复制到剪贴板')
  else ElMessage.warning('复制失败，请手动选择令牌文本复制')
}

async function revoke(item: UserToken) {
  try {
    await ElMessageBox.confirm(
      `撤销后「${item.name || '未命名令牌'}」将立即失效，使用该令牌的接口与 MCP 调用都会被拒绝。`,
      '撤销访问令牌',
      { type: 'warning', confirmButtonText: '撤销', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  try {
    await revokeMyToken(item.id)
    ElMessage.success('令牌已撤销')
    await loadTokens()
  } catch {
    /* 统一拦截 */
  }
}

onMounted(loadAll)
</script>

<style scoped lang="scss">
.profile-view {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.title-wrap {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.subtitle {
  font-size: 12.5px;
  color: var(--app-text-3);
}

.account-card {
  display: flex;
  gap: 18px;
  align-items: center;

  .avatar {
    display: inline-flex;
    flex: none;
    align-items: center;
    justify-content: center;
    width: 56px;
    height: 56px;
    font-size: 22px;
    font-weight: 700;
    color: #fff;
    background: linear-gradient(135deg, var(--app-primary), #7c5cfc);
    border-radius: 16px;
  }

  .account-main {
    min-width: 0;
    flex: 1;
  }

  .account-name {
    display: flex;
    gap: 8px;
    align-items: center;
    font-size: 17px;
    font-weight: 600;
    color: var(--app-text-1);
  }

  .account-meta {
    display: flex;
    gap: 16px;
    margin-top: 4px;
    font-size: 12.5px;
    color: var(--app-text-3);
  }

  .role-tags {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    margin-top: 10px;
  }

  .account-stats {
    display: flex;
    flex: none;
    gap: 10px;
  }

  .stat {
    display: flex;
    flex-direction: column;
    gap: 2px;
    align-items: center;
    justify-content: center;
    min-width: 88px;
    padding: 10px 14px;
    background: var(--app-surface-soft, var(--app-surface));
    border: 1px solid var(--app-border);
    border-radius: 12px;

    b {
      font-size: 20px;
      font-weight: 700;
      color: var(--app-primary);
    }

    span {
      font-size: 11.5px;
      color: var(--app-text-3);
    }
  }
}

.profile-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.35fr) minmax(340px, 1fr);
  gap: 16px;
  align-items: start;
}

.card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;

  .card-title {
    display: flex;
    gap: 6px;
    align-items: center;
    font-size: 14.5px;
    font-weight: 600;
    color: var(--app-text-1);
  }
}

.muted {
  font-size: 12px;
  color: var(--app-text-3);
}

.super-hint {
  padding: 8px 12px;
  margin: 0 0 12px;
  font-size: 12.5px;
  color: var(--app-text-2);
  background: var(--app-surface-soft, var(--app-surface));
  border: 1px dashed var(--app-border-strong, var(--app-border));
  border-radius: 10px;
}

.perm-block {
  margin-bottom: 14px;

  &:last-child {
    margin-bottom: 0;
  }
}

.perm-module {
  margin-bottom: 6px;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--app-text-2);
}

.perm-list {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: 8px;
}

.perm-item {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: baseline;
  padding: 9px 12px;
  background: var(--app-surface-soft, var(--app-surface));
  border: 1px solid var(--app-border);
  border-radius: 10px;

  .perm-label {
    font-size: 12.5px;
    font-weight: 600;
    color: var(--app-text-1);
  }

  .perm-code {
    padding: 1px 6px;
    font-family: 'SFMono-Regular', Consolas, monospace;
    font-size: 11px;
    color: var(--app-primary);
    background: var(--app-primary-softer, rgb(99 102 241 / 10%));
    border-radius: 6px;
  }

  .perm-desc {
    flex-basis: 100%;
    font-size: 11.5px;
    line-height: 1.5;
    color: var(--app-text-3);
  }
}

.token-tip {
  margin: 0 0 12px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--app-text-3);
}

.token-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.token-item {
  padding: 12px 14px;
  background: var(--app-surface-soft, var(--app-surface));
  border: 1px solid var(--app-border);
  border-radius: 12px;

  &.is-off {
    opacity: 0.62;
  }

  .token-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;

    strong {
      font-size: 13px;
      color: var(--app-text-1);
    }
  }

  .token-prefix {
    display: inline-block;
    margin-top: 6px;
    font-family: 'SFMono-Regular', Consolas, monospace;
    font-size: 11.5px;
    color: var(--app-text-2);
  }

  .token-perms {
    display: flex;
    flex-wrap: wrap;
    gap: 5px;
    align-items: center;
    margin-top: 8px;
  }

  .token-meta {
    display: flex;
    flex-wrap: wrap;
    gap: 12px;
    margin-top: 8px;
    font-size: 11.5px;
    color: var(--app-text-3);
  }

  .token-actions {
    display: flex;
    justify-content: flex-end;
    margin-top: 4px;
  }
}

.token-empty {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 22px 14px;
  text-align: center;
  border: 1px dashed var(--app-border-strong, var(--app-border));
  border-radius: 12px;

  span {
    font-size: 13px;
    color: var(--app-text-2);
  }

  small {
    font-size: 11.5px;
    color: var(--app-text-3);
  }
}

.usage-box {
  padding: 12px 14px;
  margin-top: 14px;
  background: var(--app-surface-soft, var(--app-surface));
  border: 1px solid var(--app-border);
  border-radius: 12px;

  .usage-title {
    margin-bottom: 8px;
    font-size: 12.5px;
    font-weight: 600;
    color: var(--app-text-2);
  }

  .usage-line {
    display: flex;
    gap: 10px;
    align-items: baseline;
    margin-top: 6px;
    font-size: 11.5px;

    span {
      flex: none;
      width: 62px;
      color: var(--app-text-3);
    }

    code {
      padding: 2px 6px;
      overflow-wrap: anywhere;
      font-family: 'SFMono-Regular', Consolas, monospace;
      color: var(--app-text-2);
      background: var(--app-bg);
      border-radius: 6px;
    }
  }
}

.form-tip {
  padding-left: 84px;
  margin: 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--app-text-3);
}

.expiry-select {
  width: 180px;
}

.token-result {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.token-secret {
  display: flex;
  gap: 10px;
  align-items: center;
  padding: 12px 14px;
  background: var(--app-surface-soft, var(--app-surface));
  border: 1px solid var(--app-border-strong, var(--app-border));
  border-radius: 10px;

  code {
    flex: 1;
    overflow-wrap: anywhere;
    font-family: 'SFMono-Regular', Consolas, monospace;
    font-size: 12.5px;
    color: var(--app-text-1);
  }
}

.token-result-perms {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}

@media (max-width: 1080px) {
  .profile-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .account-card {
    flex-wrap: wrap;
  }
}
</style>
