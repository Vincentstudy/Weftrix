import request from './request'

export interface PermissionItem {
  code: string
  label: string
  description: string
}

export interface PermissionGroup {
  module: string
  items: PermissionItem[]
}

export interface RoleBrief {
  id: string
  name: string
}

export interface Role {
  id: string
  name: string
  description: string
  permissions: string[]
  is_builtin: boolean
  created_at: string
}

export interface RbacUser {
  id: string
  username: string
  display_name: string
  auth_source: string
  phone: string
  roles: RoleBrief[]
  created_at: string
}

export interface RolePayload {
  name: string
  description: string
  permissions: string[]
}

export interface ResourceOption {
  id: string
  name: string
}

export interface ResourceOptions {
  /** 支持资源级细化的权限码：权限码 -> 资源类型（preset / kb） */
  resource_codes: Record<string, string>
  presets: ResourceOption[]
  knowledge_bases: ResourceOption[]
}

export interface UserPayload {
  username: string
  password: string
  display_name: string
  phone?: string
  role_ids: string[]
}

export function listPermissions() {
  return request.get<PermissionGroup[]>('/rbac/permissions')
}

/** 资源级授权可选项（Agent 预设 / 知识库） */
export function listResourceOptions() {
  return request.get<ResourceOptions>('/rbac/resources')
}

export function listRoles() {
  return request.get<Role[]>('/rbac/roles')
}

export function createRole(data: RolePayload) {
  return request.post<Role>('/rbac/roles', data)
}

export function updateRole(id: string, data: RolePayload) {
  return request.put<Role>(`/rbac/roles/${id}`, data)
}

export function deleteRole(id: string) {
  return request.delete(`/rbac/roles/${id}`)
}

export function listUsers() {
  return request.get<RbacUser[]>('/rbac/users')
}

export function createUser(data: UserPayload) {
  return request.post<RbacUser>('/rbac/users', data)
}

export function setUserRoles(id: string, roleIds: string[]) {
  return request.put<RbacUser>(`/rbac/users/${id}/roles`, { role_ids: roleIds })
}

/** 绑定 / 解绑用户手机号（用于手机验证码登录），传空字符串表示解绑 */
export function setUserPhone(id: string, phone: string) {
  return request.put<RbacUser>(`/rbac/users/${id}/phone`, { phone })
}

/** 重置本地用户登录密码（仅 auth_source=local 可用） */
export function setUserPassword(id: string, password: string) {
  return request.put<RbacUser>(`/rbac/users/${id}/password`, { password })
}
