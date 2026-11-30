<template>
  <div class="rbac-view">
    <div class="rbac-head">
      <div class="head-text">
        <strong>权限管理</strong>
        <small>角色绑定权限，用户分配角色；全平台所有接口按权限码实时校验，未授权即拒绝</small>
      </div>
      <div class="head-actions">
        <el-button :icon="Refresh" circle :loading="loading" @click="loadAll" />
        <el-button :icon="Plus" @click="openCreateUser">新建用户</el-button>
        <el-button type="primary" :icon="Plus" @click="openCreateRole">新建角色</el-button>
      </div>
    </div>

    <section class="rbac-section">
      <div class="section-head">
        <span class="section-title">角色与权限</span>
        <span class="section-count">{{ roles.length }} 个角色</span>
      </div>

      <el-table v-loading="loading" :data="roles" row-key="id" size="default">
        <el-table-column label="角色" min-width="160">
          <template #default="{ row }">
            <div class="role-cell">
              <el-icon :size="15"><UserFilled /></el-icon>
              <span class="role-name">{{ row.name }}</span>
              <span v-if="row.is_builtin" class="builtin-tag">内置</span>
              <span v-if="isSuperRole(row)" class="super-tag">全部权限</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="说明" min-width="200">
          <template #default="{ row }">
            <span class="muted">{{ row.description || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="权限" width="150">
          <template #default="{ row }">
            <el-tooltip :content="permissionSummary(row)" placement="top">
              <span class="perm-count">
                {{ isSuperRole(row) ? '全部' : `${row.permissions.length} 项` }}
              </span>
            </el-tooltip>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="150" align="right">
          <template #default="{ row }">
            <el-button
              size="small"
              link
              type="primary"
              :icon="EditPen"
              :disabled="isSuperRole(row)"
              @click="openEditRole(row)"
            >
              编辑
            </el-button>
            <el-button
              size="small"
              link
              type="danger"
              :icon="Delete"
              :disabled="row.is_builtin"
              @click="removeRole(row)"
            >
              删除
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </section>

    <section class="rbac-section">
      <div class="section-head">
        <span class="section-title">用户授权</span>
        <span class="section-count">{{ users.length }} 个用户</span>
      </div>

      <el-table v-loading="loading" :data="users" row-key="id" size="default">
        <el-table-column label="用户" min-width="180">
          <template #default="{ row }">
            <div class="user-cell">
              <span class="avatar">{{ (row.display_name || row.username).slice(0, 1).toUpperCase() }}</span>
              <div class="user-text">
                <span class="user-name">{{ row.username }}</span>
                <span class="user-sub">{{ row.display_name || '—' }}</span>
              </div>
              <span class="source-tag" :class="row.auth_source === 'ldap' ? 'ldap' : 'local'">
                {{ row.auth_source === 'ldap' ? 'LDAP' : '本地' }}
              </span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="角色" min-width="220">
          <template #default="{ row }">
            <div class="role-tags">
              <el-tag
                v-for="role in row.roles"
                :key="role.id"
                size="small"
                effect="light"
                :type="role.name === '超级管理员' ? 'warning' : 'info'"
              >
                {{ role.name }}
              </el-tag>
              <span v-if="!row.roles.length" class="muted">未分配角色</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="手机号" width="150">
          <template #default="{ row }">
            <span v-if="row.phone" class="phone-text">{{ row.phone }}</span>
            <span v-else class="muted">未绑定</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="286" align="right">
          <template #default="{ row }">
            <el-button size="small" link type="primary" :icon="Key" @click="openAssign(row)">
              分配角色
            </el-button>
            <el-button
              size="small"
              link
              type="primary"
              :icon="Iphone"
              :disabled="row.auth_source !== 'local'"
              @click="openBindPhone(row)"
            >
              手机号
            </el-button>
            <el-button
              size="small"
              link
              type="primary"
              :icon="Lock"
              :disabled="row.auth_source !== 'local'"
              @click="openResetPassword(row)"
            >
              重置密码
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </section>

    <!-- 角色编辑 -->
    <el-dialog
      v-model="roleDialog"
      :title="editingRole ? '编辑角色' : '新建角色'"
      width="min(1080px, 94vw)"
      top="6vh"
      append-to-body
      destroy-on-close
      class="role-dialog"
    >
      <template #header>
        <div class="dialog-head">
          <span class="dialog-icon"><el-icon :size="18"><Lock /></el-icon></span>
          <div class="dialog-head-text">
            <strong>{{ editingRole ? '编辑角色' : '新建角色' }}</strong>
            <small>按功能模块勾选权限；预设与知识库可精确授权到单个资源</small>
          </div>
        </div>
      </template>

      <el-form :model="roleForm" label-position="top" class="role-form">
        <div class="form-grid">
          <el-form-item label="角色名称" required>
            <el-input v-model="roleForm.name" placeholder="如：运维值班员" maxlength="64" />
          </el-form-item>
          <el-form-item label="角色说明">
            <el-input
              v-model="roleForm.description"
              placeholder="简要描述该角色的职责范围"
              maxlength="256"
            />
          </el-form-item>
        </div>

        <div class="section-headline">
          <div class="section-headline-text">
            <strong>功能权限</strong>
            <small>全平台每个功能模块都必须显式授权，未勾选即拒绝访问</small>
          </div>
          <div class="section-headline-actions">
            <span class="perm-total">已选 {{ roleForm.permissions.length }} 项</span>
            <el-button link size="small" @click="clearPermissions">清空</el-button>
          </div>
        </div>

        <div class="perm-groups">
          <div v-for="group in permissionGroups" :key="group.module" class="perm-group">
            <div class="perm-group-head">
              <span class="perm-group-title">{{ group.module }}</span>
              <span class="perm-group-count">{{ group.items.length }}</span>
              <el-button link size="small" @click="toggleGroup(group)">
                {{ isGroupAll(group) ? '取消全选' : '全选' }}
              </el-button>
            </div>
            <el-checkbox-group
              v-model="roleForm.permissions"
              class="perm-items"
              @change="normalizeScoped"
            >
              <el-checkbox
                v-for="item in group.items"
                :key="item.code"
                :value="item.code"
                class="perm-item"
              >
                <span class="perm-label">{{ item.label }}</span>
                <span class="perm-code">{{ item.code }}</span>
              </el-checkbox>
            </el-checkbox-group>
          </div>
        </div>

        <div class="section-headline resource-headline">
          <div class="section-headline-text">
            <strong>资源级授权</strong>
            <small>不勾选模块级权限时，可只授权指定的 Agent 预设 / 知识库</small>
          </div>
        </div>

        <div class="resource-grid">
          <div v-for="rg in resourceGroups" :key="rg.kind" class="resource-card">
            <div class="resource-card-head">
              <span class="resource-title">{{ rg.title }}</span>
              <span class="resource-count">{{ rg.items.length }} 个可选</span>
            </div>
            <div class="scope-tags">
              <span
                v-for="code in rg.codes"
                :key="code"
                class="scope-tag"
                :class="{ full: hasBase(code) }"
              >
                {{ labelOf(code) }}：{{ hasBase(code) ? '全部' : `${scopeIds(code).length} 项` }}
              </span>
            </div>
            <div v-if="!rg.items.length" class="muted resource-empty">
              暂无可授权的{{ rg.title }}
            </div>
            <div v-else class="resource-list">
              <div v-for="item in rg.items" :key="item.id" class="resource-row">
                <span class="resource-name" :title="item.name">{{ item.name }}</span>
                <div class="resource-ops">
                  <el-checkbox
                    v-for="code in rg.codes"
                    :key="code"
                    :model-value="scopeSelected(code, item.id)"
                    :disabled="hasBase(code)"
                    @change="toggleScope(code, item.id, $event)"
                  >
                    {{ labelOf(code) }}
                  </el-checkbox>
                </div>
              </div>
            </div>
          </div>
        </div>
      </el-form>

      <template #footer>
        <div class="dialog-footer">
          <span class="footer-hint">保存后立即生效，权限在每次请求时实时校验</span>
          <div class="footer-actions">
            <el-button @click="roleDialog = false">取消</el-button>
            <el-button type="primary" :loading="saving" @click="saveRole">保存角色</el-button>
          </div>
        </div>
      </template>
    </el-dialog>

    <!-- 新建用户 -->
    <el-dialog v-model="userDialog" title="新建本地用户" width="520px" append-to-body destroy-on-close>
      <el-form :model="userForm" label-width="82px" label-position="left">
        <el-form-item label="用户名">
          <el-input v-model="userForm.username" placeholder="字母、数字、下划线、短横线" />
        </el-form-item>
        <el-form-item label="显示名">
          <el-input v-model="userForm.display_name" placeholder="可选" />
        </el-form-item>
        <el-form-item label="初始密码">
          <el-input v-model="userForm.password" type="password" show-password placeholder="登录密码" />
        </el-form-item>
        <el-form-item label="手机号">
          <el-input v-model="userForm.phone" maxlength="11" placeholder="可选，用于手机验证码登录" />
        </el-form-item>
        <el-form-item label="角色">
          <el-select v-model="userForm.role_ids" multiple placeholder="选择角色" style="width: 100%">
            <el-option v-for="role in roles" :key="role.id" :label="role.name" :value="role.id" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="userDialog = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveUser">创建用户</el-button>
      </template>
    </el-dialog>

    <!-- 分配角色 -->
    <el-dialog v-model="assignDialog" title="分配角色" width="480px" append-to-body destroy-on-close>
      <div class="assign-head">
        用户：<strong>{{ assignTarget?.username }}</strong>
      </div>
      <el-select v-model="assignRoleIds" multiple placeholder="选择角色" style="width: 100%">
        <el-option v-for="role in roles" :key="role.id" :label="role.name" :value="role.id" />
      </el-select>
      <template #footer>
        <el-button @click="assignDialog = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="saveAssign">保存授权</el-button>
      </template>
    </el-dialog>

    <!-- 重置登录密码 -->
    <el-dialog
      v-model="passwordDialog"
      title="重置登录密码"
      width="460px"
      append-to-body
      destroy-on-close
    >
      <div class="assign-head">
        用户：<strong>{{ passwordTarget?.username }}</strong>
      </div>
      <el-form :model="passwordForm" label-width="82px" label-position="left">
        <el-form-item label="新密码">
          <el-input
            v-model="passwordForm.password"
            type="password"
            show-password
            maxlength="128"
            placeholder="请输入新密码"
          />
        </el-form-item>
        <el-form-item label="确认密码">
          <el-input
            v-model="passwordForm.confirm"
            type="password"
            show-password
            maxlength="128"
            placeholder="再次输入新密码"
          />
        </el-form-item>
      </el-form>
      <div class="pwd-hint">保存后立即生效，该用户下次登录请使用新密码</div>
      <template #footer>
        <el-button @click="passwordDialog = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="savePassword">保存密码</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  Delete,
  EditPen,
  Iphone,
  Key,
  Lock,
  Plus,
  Refresh,
  UserFilled
} from '@element-plus/icons-vue'
import {
  createRole,
  createUser,
  deleteRole,
  listPermissions,
  listResourceOptions,
  listRoles,
  listUsers,
  setUserPassword,
  setUserPhone,
  setUserRoles,
  updateRole
} from '@/api/rbac'
import type { PermissionGroup, RbacUser, ResourceOptions, Role } from '@/api/rbac'

const roles = ref<Role[]>([])
const users = ref<RbacUser[]>([])
const permissionGroups = ref<PermissionGroup[]>([])
const resourceOptions = ref<ResourceOptions>({
  resource_codes: {},
  presets: [],
  knowledge_bases: []
})
const loading = ref(false)
const saving = ref(false)

const roleDialog = ref(false)
const editingRole = ref<Role | null>(null)
const roleForm = reactive({ name: '', description: '', permissions: [] as string[] })

const userDialog = ref(false)
const userForm = reactive({
  username: '',
  display_name: '',
  password: '',
  phone: '',
  role_ids: [] as string[]
})

const assignDialog = ref(false)
const assignTarget = ref<RbacUser | null>(null)
const assignRoleIds = ref<string[]>([])

const passwordDialog = ref(false)
const passwordTarget = ref<RbacUser | null>(null)
const passwordForm = reactive({ password: '', confirm: '' })

const permissionLabels = computed(() => {
  const map = new Map<string, string>()
  permissionGroups.value.forEach((group) =>
    group.items.forEach((item) => map.set(item.code, item.label))
  )
  return map
})

const resourceNames = computed(() => {
  const map = new Map<string, string>()
  resourceOptions.value.presets.forEach((item) => map.set(item.id, item.name))
  resourceOptions.value.knowledge_bases.forEach((item) => map.set(item.id, item.name))
  return map
})

/** 资源级授权分组：Agent 预设 / 知识库，各自对应的可细化权限码 */
const resourceGroups = computed(() => {
  const titles: Record<string, string> = { preset: 'Agent 预设', kb: '自有知识库' }
  const items: Record<string, ResourceOptions['presets']> = {
    preset: resourceOptions.value.presets,
    kb: resourceOptions.value.knowledge_bases
  }
  const kinds = Array.from(new Set(Object.values(resourceOptions.value.resource_codes)))
  return kinds.map((kind) => ({
    kind,
    title: titles[kind] ?? kind,
    items: items[kind] ?? [],
    codes: Object.entries(resourceOptions.value.resource_codes)
      .filter(([, value]) => value === kind)
      .map(([code]) => code)
  }))
})

onMounted(loadAll)

async function loadAll() {
  loading.value = true
  try {
    const [rolesRes, usersRes, permsRes, resourcesRes] = await Promise.all([
      listRoles(),
      listUsers(),
      listPermissions(),
      listResourceOptions()
    ])
    roles.value = rolesRes.data
    users.value = usersRes.data
    permissionGroups.value = permsRes.data
    resourceOptions.value = resourcesRes.data
  } finally {
    loading.value = false
  }
}

function isSuperRole(role: Role) {
  return role.permissions.includes('*')
}

function describePermission(code: string) {
  const [base, resourceId] = code.split(':')
  const label = permissionLabels.value.get(base) || base
  if (!resourceId) return label
  return `${label}（${resourceNames.value.get(resourceId) || resourceId}）`
}

function permissionSummary(role: Role) {
  if (isSuperRole(role)) return '拥有平台全部权限'
  return role.permissions.map(describePermission).join('、') || '未分配权限'
}

/** 模块级权限是否已勾选（勾选后该模块全部资源可用） */
function hasBase(code: string) {
  return roleForm.permissions.includes(code)
}

function scopeIds(code: string) {
  const prefix = `${code}:`
  return roleForm.permissions
    .filter((item) => item.startsWith(prefix))
    .map((item) => item.slice(prefix.length))
}

function scopeSelected(code: string, resourceId: string) {
  return roleForm.permissions.includes(`${code}:${resourceId}`)
}

function toggleScope(code: string, resourceId: string, checked: unknown) {
  const value = `${code}:${resourceId}`
  if (checked) {
    if (!roleForm.permissions.includes(value)) roleForm.permissions.push(value)
    return
  }
  roleForm.permissions = roleForm.permissions.filter((item) => item !== value)
}

/** 勾选模块级权限后移除同模块的资源级细分，避免重复授权 */
function normalizeScoped() {
  const granted = new Set(
    roleForm.permissions.filter((item) => !item.includes(':')).map((item) => item)
  )
  roleForm.permissions = roleForm.permissions.filter((item) => {
    if (!item.includes(':')) return true
    return !granted.has(item.split(':')[0])
  })
}

function isGroupAll(group: PermissionGroup) {
  return group.items.every((item) => roleForm.permissions.includes(item.code))
}

function toggleGroup(group: PermissionGroup) {
  const codes = group.items.map((item) => item.code)
  if (isGroupAll(group)) {
    roleForm.permissions = roleForm.permissions.filter((item) => !codes.includes(item))
    return
  }
  roleForm.permissions = Array.from(new Set([...roleForm.permissions, ...codes]))
}

function clearPermissions() {
  roleForm.permissions = []
}

function labelOf(code: string) {
  return permissionLabels.value.get(code.split(':')[0]) || code
}

function openCreateRole() {
  editingRole.value = null
  roleForm.name = ''
  roleForm.description = ''
  roleForm.permissions = []
  roleDialog.value = true
}

function openEditRole(role: Role) {
  editingRole.value = role
  roleForm.name = role.name
  roleForm.description = role.description
  roleForm.permissions = [...role.permissions]
  roleDialog.value = true
}

async function saveRole() {
  if (!roleForm.name.trim()) {
    ElMessage.warning('请填写角色名称')
    return
  }
  if (!roleForm.permissions.length) {
    ElMessage.warning('请至少勾选一项权限')
    return
  }
  saving.value = true
  try {
    const payload = {
      name: roleForm.name.trim(),
      description: roleForm.description.trim(),
      permissions: roleForm.permissions
    }
    if (editingRole.value) {
      await updateRole(editingRole.value.id, payload)
      ElMessage.success('角色已更新')
    } else {
      await createRole(payload)
      ElMessage.success('角色已创建')
    }
    roleDialog.value = false
    await loadAll()
  } finally {
    saving.value = false
  }
}

async function removeRole(role: Role) {
  try {
    await ElMessageBox.confirm(
      `确定删除角色「${role.name}」？若仍有用户绑定将无法删除。`,
      '删除角色',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  await deleteRole(role.id)
  ElMessage.success('角色已删除')
  await loadAll()
}

function openCreateUser() {
  userForm.username = ''
  userForm.display_name = ''
  userForm.password = ''
  userForm.phone = ''
  userForm.role_ids = []
  userDialog.value = true
}

async function saveUser() {
  if (!userForm.username.trim() || !userForm.password) {
    ElMessage.warning('请填写用户名和初始密码')
    return
  }
  const phone = userForm.phone.trim()
  if (phone && !/^1[3-9]\d{9}$/.test(phone)) {
    ElMessage.warning('请输入正确的 11 位手机号，或留空')
    return
  }
  saving.value = true
  try {
    await createUser({
      username: userForm.username.trim(),
      display_name: userForm.display_name.trim(),
      password: userForm.password,
      phone,
      role_ids: userForm.role_ids
    })
    ElMessage.success('用户已创建')
    userDialog.value = false
    await loadAll()
  } finally {
    saving.value = false
  }
}

/** 绑定 / 解绑手机号：登录时可用手机验证码方式进入系统 */
async function openBindPhone(user: RbacUser) {
  try {
    const { value } = await ElMessageBox.prompt('用于接收登录验证码，留空表示解绑', `手机号 · ${user.username}`, {
      inputValue: user.phone || '',
      inputPlaceholder: '请输入 11 位手机号',
      inputValidator: (v: string) => {
        const val = (v || '').trim()
        return !val || /^1[3-9]\d{9}$/.test(val) || '请输入正确的 11 位手机号'
      },
      confirmButtonText: '保存',
      cancelButtonText: '取消'
    })
    await setUserPhone(user.id, (value || '').trim())
    ElMessage.success('手机号已更新')
    await loadAll()
  } catch {
    /* 用户取消或接口报错（提示由拦截器统一展示） */
  }
}

function openAssign(user: RbacUser) {
  assignTarget.value = user
  assignRoleIds.value = user.roles.map((role) => role.id)
  assignDialog.value = true
}

async function saveAssign() {
  if (!assignTarget.value) return
  saving.value = true
  try {
    await setUserRoles(assignTarget.value.id, assignRoleIds.value)
    ElMessage.success('角色授权已更新')
    assignDialog.value = false
    await loadAll()
  } finally {
    saving.value = false
  }
}

/** 管理员重置本地用户密码：保存后立即生效 */
function openResetPassword(user: RbacUser) {
  passwordTarget.value = user
  passwordForm.password = ''
  passwordForm.confirm = ''
  passwordDialog.value = true
}

async function savePassword() {
  if (!passwordTarget.value) return
  if (!passwordForm.password) {
    ElMessage.warning('请输入新密码')
    return
  }
  if (passwordForm.password !== passwordForm.confirm) {
    ElMessage.warning('两次输入的密码不一致')
    return
  }
  saving.value = true
  try {
    await setUserPassword(passwordTarget.value.id, passwordForm.password)
    ElMessage.success(`已重置 ${passwordTarget.value.username} 的登录密码`)
    passwordDialog.value = false
  } finally {
    saving.value = false
  }
}
</script>

<style scoped lang="scss">
.rbac-view {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 18px 20px;
}

.rbac-head {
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

.rbac-section {
  padding: 14px 16px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-sm);
}

.section-head {
  display: flex;
  align-items: center;
  gap: 8px;
  padding-bottom: 10px;
  margin-bottom: 4px;
  border-bottom: 1px dashed var(--app-border);
}

.section-title {
  font-size: 12.5px;
  font-weight: 700;
  color: var(--app-text-2);
}

.section-count {
  padding: 0 7px;
  font-size: 10.5px;
  color: var(--app-text-3);
  background: var(--app-surface-soft);
  border-radius: 999px;
}

.role-cell,
.user-cell {
  display: flex;
  align-items: center;
  gap: 8px;
}

.role-cell {
  color: var(--app-primary);
}

.role-name,
.user-name {
  font-size: 13px;
  color: var(--app-text-1);
}

.builtin-tag {
  padding: 1px 7px;
  font-size: 10px;
  color: var(--app-text-3);
  background: var(--app-surface-soft);
  border-radius: 999px;
}

.super-tag {
  padding: 1px 7px;
  font-size: 10px;
  color: #a15c0a;
  background: rgb(245 158 11 / 14%);
  border-radius: 999px;
}

.perm-count {
  font-size: 12px;
  color: var(--app-text-2);
  cursor: default;
}

.muted {
  font-size: 12px;
  color: var(--app-text-3);
}

.user-text {
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.user-sub {
  font-size: 11px;
  color: var(--app-text-3);
}

.phone-text {
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 12px;
  color: var(--app-text-2);
  letter-spacing: 0.3px;
}

.avatar {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  font-size: 11.5px;
  font-weight: 600;
  color: #fff;
  background: linear-gradient(135deg, var(--app-primary), #7c5cfc);
  border-radius: 50%;
}

.source-tag {
  padding: 1px 7px;
  font-size: 10px;
  border-radius: 999px;

  &.ldap {
    color: #1c64b8;
    background: rgb(59 130 246 / 13%);
  }

  &.local {
    color: var(--app-text-3);
    background: var(--app-surface-soft);
  }
}

.role-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.role-form :deep(.el-form-item__label) {
  padding-bottom: 4px;
  font-size: 12px;
  font-weight: 600;
  color: var(--app-text-2);
}

.form-grid {
  display: grid;
  grid-template-columns: 1fr 1.5fr;
  gap: 0 16px;
}

.section-headline {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 12px;
  margin: 4px 0 10px;
}

.section-headline-text {
  display: flex;
  flex-direction: column;
  gap: 2px;

  strong {
    font-size: 13px;
    font-weight: 700;
    color: var(--app-text-1);
  }

  small {
    font-size: 11px;
    color: var(--app-text-3);
  }
}

.section-headline-actions {
  display: flex;
  align-items: center;
  gap: 10px;
}

.perm-total {
  padding: 1px 9px;
  font-size: 10.5px;
  color: var(--app-primary);
  background: rgb(59 130 246 / 12%);
  border-radius: 999px;
}

.perm-groups {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  width: 100%;
}

.perm-group {
  padding: 10px 12px;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 10px;
}

.perm-group-head {
  display: flex;
  align-items: center;
  gap: 7px;
  padding-bottom: 6px;
  margin-bottom: 6px;
  border-bottom: 1px dashed var(--app-border);

  .el-button {
    margin-left: auto;
  }
}

.perm-group-title {
  font-size: 12px;
  font-weight: 700;
  color: var(--app-text-2);
}

.perm-group-count {
  padding: 0 6px;
  font-size: 10px;
  color: var(--app-text-3);
  background: var(--app-surface);
  border-radius: 999px;
}

.perm-items {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.perm-item {
  height: 25px;
  margin-right: 0;
}

.perm-label {
  font-size: 12.5px;
  color: var(--app-text-1);
}

.perm-code {
  margin-left: 6px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 10.5px;
  color: var(--app-text-3);
}

.resource-headline {
  margin-top: 18px;
}

.resource-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.resource-card {
  overflow: hidden;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 10px;
}

.resource-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 9px 12px;
  background: var(--app-surface-soft);
  border-bottom: 1px solid var(--app-border);
}

.resource-title {
  font-size: 12px;
  font-weight: 700;
  color: var(--app-text-2);
}

.resource-count {
  font-size: 10.5px;
  color: var(--app-text-3);
}

.scope-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  padding: 8px 12px 0;
}

.scope-tag {
  padding: 1px 8px;
  font-size: 10.5px;
  color: var(--app-text-3);
  background: var(--app-surface-soft);
  border-radius: 999px;

  &.full {
    color: #1c64b8;
    background: rgb(59 130 246 / 12%);
  }
}

.resource-list {
  max-height: 236px;
  padding: 4px 12px 8px;
  overflow-y: auto;
}

.resource-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 5px 0;
  border-bottom: 1px dashed var(--app-border);

  &:last-child {
    border-bottom: none;
  }
}

.resource-name {
  max-width: 52%;
  overflow: hidden;
  font-size: 12px;
  color: var(--app-text-1);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.resource-ops {
  display: flex;
  gap: 14px;

  .el-checkbox {
    margin-right: 0;
  }
}

.resource-empty {
  padding: 12px;
}

.dialog-head {
  display: flex;
  align-items: center;
  gap: 10px;
}

.dialog-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  color: #fff;
  background: linear-gradient(135deg, var(--app-primary), #7c5cfc);
  border-radius: 10px;
}

.dialog-head-text {
  display: flex;
  flex-direction: column;
  gap: 2px;

  strong {
    font-size: 15px;
    color: var(--app-text-1);
  }

  small {
    font-size: 11.5px;
    color: var(--app-text-3);
  }
}

.dialog-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.footer-hint {
  font-size: 11px;
  color: var(--app-text-3);
}

.footer-actions {
  display: flex;
  gap: 8px;
}

@media (max-width: 900px) {
  .form-grid,
  .perm-groups,
  .resource-grid {
    grid-template-columns: 1fr;
  }
}

.assign-head {
  margin-bottom: 12px;
  font-size: 12.5px;
  color: var(--app-text-2);

  strong {
    color: var(--app-text-1);
  }
}

.pwd-hint {
  padding-left: 82px;
  margin-top: -4px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--app-text-3);
}
</style>

<style lang="scss">
/* 角色弹窗通过 append-to-body 挂载在 body 上，外壳样式需全局声明 */
.role-dialog.el-dialog {
  padding: 0;
  margin-bottom: 6vh;
  overflow: hidden;
  border-radius: 16px;
  box-shadow: 0 24px 64px rgb(15 23 42 / 18%);
}

.role-dialog .el-dialog__header {
  padding: 16px 24px;
  margin: 0;
  background: linear-gradient(180deg, var(--app-surface), var(--app-surface-soft));
  border-bottom: 1px solid var(--app-border);
}

.role-dialog .el-dialog__body {
  max-height: 66vh;
  padding: 16px 24px 8px;
  overflow-y: auto;
}

.role-dialog .el-dialog__footer {
  padding: 12px 24px;
  background: var(--app-surface-soft);
  border-top: 1px solid var(--app-border);
}

.role-dialog .el-dialog__headerbtn {
  top: 14px;
  right: 18px;
}
</style>
