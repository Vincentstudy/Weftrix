import request from './request'
import type { PermissionGroup } from './rbac'

// ---- 认证 ----

export interface LoginResult {
  token: string
  username: string
  display_name: string
  auth_source: string
  roles: string[]
  permissions: string[]
  is_superuser: boolean
}

export interface MeResult {
  username: string
  display_name: string
  auth_source: string
  roles: string[]
  permissions: string[]
  is_superuser: boolean
}

export interface LoginMethods {
  ldap_enabled: boolean
  oidc_enabled: boolean
  oidc_button_text: string
  sms_enabled: boolean
}

export interface SmsCodeResult {
  expires_in: number
  resend_in: number
  /** 未配置短信网关且开启调试时返回，便于内网自测 */
  debug_code: string
  delivered: boolean
}

export function login(username: string, password: string, useLdap = false) {
  return request.post<LoginResult>('/auth/login', { username, password, use_ldap: useLdap })
}

/** 登录页可用的外部认证入口（公开接口） */
export function fetchLoginMethods() {
  return request.get<LoginMethods>('/auth/login-methods')
}

/** 向已绑定账号的手机号发送登录验证码 */
export function sendSmsCode(phone: string) {
  return request.post<SmsCodeResult>('/auth/sms/code', { phone })
}

/** 手机号 + 验证码登录 */
export function smsLogin(phone: string, code: string) {
  return request.post<LoginResult>('/auth/sms/login', { phone, code })
}

export function fetchMe() {
  return request.get<MeResult>('/auth/me')
}

// ---- 个人中心：权限目录与访问令牌 ----

export interface UserToken {
  id: string
  name: string
  /** 令牌前缀，仅用于识别，不含明文 */
  token_prefix: string
  permissions: string[]
  enabled: boolean
  expires_at: string | null
  last_used_at: string | null
  created_at: string | null
}

export interface UserTokenCreated {
  /** 明文令牌，仅创建时返回一次 */
  token: string
  item: UserToken
}

export interface UserTokenPayload {
  name: string
  permissions: string[]
  /** 有效期（天），0 表示长期有效 */
  expires_in_days: number
}

/** 权限目录（登录即可访问），用于展示权限与选择令牌范围 */
export function fetchPermissionCatalog() {
  return request.get<PermissionGroup[]>('/auth/permission-catalog')
}

export function listMyTokens() {
  return request.get<UserToken[]>('/auth/tokens')
}

export function createMyToken(data: UserTokenPayload) {
  return request.post<UserTokenCreated>('/auth/tokens', data)
}

/** 撤销令牌（立即失效，记录保留） */
export function revokeMyToken(id: string) {
  return request.delete(`/auth/tokens/${id}`)
}

export function getToken() {
  return localStorage.getItem('aiops_token')
}

export function setToken(token: string) {
  localStorage.setItem('aiops_token', token)
}

export function clearToken() {
  localStorage.removeItem('aiops_token')
}
