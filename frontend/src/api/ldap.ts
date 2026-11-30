import request from './request'

export interface LdapConfig {
  enabled: boolean
  server_url: string
  bind_dn: string
  bind_password: string
  bind_password_set?: boolean
  base_dn: string
  user_search_base: string
  user_filter: string
  user_dn_template: string
  use_starttls: boolean
  connect_timeout: number
  default_role_id: string | null
  auto_create_user: boolean
  updated_at?: string | null
}

export interface LdapTestPayload extends LdapConfig {
  test_username?: string
  test_password?: string
}

export interface LdapTestResult {
  ok: boolean
  server_ok: boolean
  user_ok: boolean | null
  message: string
  user_dn: string
  display_name: string
  mail: string
}

export function getLdapConfig() {
  return request.get<LdapConfig>('/ldap/config')
}

export function saveLdapConfig(data: LdapConfig) {
  return request.put<LdapConfig>('/ldap/config', data)
}

export function testLdap(data: LdapTestPayload) {
  return request.post<LdapTestResult>('/ldap/test', data)
}

export interface LdapUser {
  username: string
  display_name: string
  mail: string
  department: string
  description: string
  dn: string
}

export interface LdapUserListResult {
  total: number
  users: LdapUser[]
}

export function fetchLdapUsers(params?: {
  search_base?: string
  ldap_filter?: string
  limit?: number
}) {
  return request.get<LdapUserListResult>('/ldap/users', { params })
}

export interface LdapSyncResult {
  ldap_total: number
  created: number
  updated: number
  skipped: number
  synced_at: string
}

export function syncLdapUsers(params?: {
  search_base?: string
  ldap_filter?: string
  limit?: number
}) {
  return request.post<LdapSyncResult>('/ldap/sync', null, { params })
}
