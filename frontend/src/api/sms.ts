import request from './request'
import type { SmsConfig, SmsProviderMeta, SmsTestResult } from '@/types'

/** 可对接的短信平台（调试 / 自定义网关 / 华为云 / 阿里云） */
export function listSmsProviders() {
  return request.get<SmsProviderMeta[]>('/sms/providers')
}

export function getSmsConfig() {
  return request.get<SmsConfig>('/sms/config')
}

export function updateSmsConfig(data: SmsConfig) {
  return request.put<SmsConfig>('/sms/config', data)
}

/** 用当前配置发送一条测试短信（固定测试验证码）；config 传入未保存的表单值 */
export function testSmsChannel(phone: string, config?: SmsConfig) {
  return request.post<SmsTestResult>('/sms/test', { phone, config: config || null })
}
