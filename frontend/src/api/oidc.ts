import request from '@/api/request'

export interface OidcConfig {
  enabled: boolean
  issuer_url: string
  logout_url: string
  client_id: string
  client_secret: string
  client_secret_set: boolean
  redirect_uri: string
  scope: string
  username_claim: string
  display_name_claim: string
  login_button_text: string
  updated_at?: string
}

export function getOidcConfig() {
  return request.get<OidcConfig>('/oidc/config')
}

export function saveOidcConfig(data: OidcConfig) {
  return request.put<OidcConfig>('/oidc/config', data)
}
