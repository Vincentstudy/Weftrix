import request from './request'

export interface ApiEndpoint {
  method: string
  path: string
  summary: string
  description: string
  auth: boolean
  has_body: boolean
  tags: string[]
  docs_url: string
}

export interface ApiGroup {
  key: string
  label: string
  count: number
  endpoints: ApiEndpoint[]
}

export interface ApiCatalog {
  title: string
  version: string
  base_path: string
  docs_url: string
  openapi_url: string
  total: number
  groups: ApiGroup[]
}

/** 开放平台 API 目录（由后端 OpenAPI 规范汇总） */
export function getApiCatalog() {
  return request.get<ApiCatalog>('/openapi/catalog')
}
