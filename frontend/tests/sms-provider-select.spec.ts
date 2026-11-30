import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus, { ElOption, ElSelect } from 'element-plus'

import SmsView from '@/views/settings/SmsView.vue'
import {
  getSmsConfig,
  listSmsProviders,
  testSmsChannel,
  updateSmsConfig
} from '@/api/sms'
import type { SmsConfig, SmsProviderMeta } from '@/types'

vi.mock('@/api/sms', () => ({
  getSmsConfig: vi.fn(),
  listSmsProviders: vi.fn(),
  updateSmsConfig: vi.fn(),
  testSmsChannel: vi.fn()
}))

const config: SmsConfig = {
  enabled: true,
  provider: 'debug',
  code_ttl_sec: 300,
  resend_sec: 60,
  template_param: 'code',
  webhook_url: '',
  webhook_token: '',
  huawei_app_key: '',
  huawei_app_secret: '',
  huawei_app_url: '',
  huawei_sender: '',
  huawei_signature: '',
  huawei_template_id: '',
  aliyun_access_key_id: '',
  aliyun_access_key_secret: '',
  aliyun_region: 'cn-hangzhou',
  aliyun_sign_name: '',
  aliyun_template_code: ''
}

const providers: SmsProviderMeta[] = [
  { provider: 'debug', label: '调试模式', description: '不发真实短信，验证码写入后端日志，仅供内网自测' },
  { provider: 'webhook', label: '自定义网关', description: '把验证码 POST 到自建网关' },
  { provider: 'huawei', label: '华为云', description: '华为云短信服务（MSG SMS v1）' },
  { provider: 'aliyun', label: '阿里云', description: '阿里云短信服务（Dysmsapi）' }
]

beforeEach(() => {
  vi.mocked(getSmsConfig).mockResolvedValue({ data: { ...config } } as never)
  vi.mocked(listSmsProviders).mockResolvedValue({ data: providers.map((row) => ({ ...row })) } as never)
  vi.mocked(updateSmsConfig).mockResolvedValue({ data: { ...config } } as never)
  vi.mocked(testSmsChannel).mockResolvedValue({ data: { delivered: false } } as never)
})

async function mountView() {
  const wrapper = mount(SmsView, {
    global: { plugins: [ElementPlus] },
    attachTo: document.body
  })
  await flushPromises()
  return wrapper
}

// 下拉面板通过 Teleport 挂到 body，用例之间需要清理残留节点
afterEach(() => {
  document.body.innerHTML = ''
})

/** 模拟 Element Plus 下拉框的真实选择顺序：先更新 v-model，再触发 change。 */
async function chooseProvider(wrapper: Awaited<ReturnType<typeof mountView>>, provider: string) {
  const select = wrapper.findComponent(ElSelect)
  select.vm.$emit('update:modelValue', provider)
  select.vm.$emit('change', provider)
  await flushPromises()
}

describe('短信平台对接下拉框', () => {
  it('以单下拉框呈现，不再渲染平台卡片网格', async () => {
    const wrapper = await mountView()

    expect(wrapper.find('.provider-select').exists()).toBe(true)
    expect(wrapper.find('.provider-grid').exists()).toBe(false)
    expect(wrapper.find('.provider-item').exists()).toBe(false)

    const select = wrapper.findComponent(ElSelect)
    expect(select.exists()).toBe(true)
    expect(select.props('modelValue')).toBe('debug')
    expect(select.props('popperClass')).toBe('sms-provider-popper')

    wrapper.unmount()
  })

  it('下拉项包含四种平台且标签正确', async () => {
    const wrapper = await mountView()

    const options = wrapper.findAllComponents(ElOption)
    expect(options).toHaveLength(4)
    expect(options.map((item) => item.props('value'))).toEqual(['debug', 'webhook', 'huawei', 'aliyun'])
    expect(options.map((item) => item.props('label'))).toEqual(['调试模式', '自定义网关', '华为云', '阿里云'])

    wrapper.unmount()
  })

  it('初始状态展示当前平台说明与启用状态', async () => {
    const wrapper = await mountView()

    expect(wrapper.find('.provider-hint').text()).toBe(providers[0].description)
    expect(wrapper.find('.status-chip').text()).toContain('已启用')
    expect(wrapper.find('.status-chip').text()).toContain('调试模式')
    expect(wrapper.find('.provider-tip').exists()).toBe(true)

    wrapper.unmount()
  })

  it('切换到阿里云后说明与表单同步更新', async () => {
    const wrapper = await mountView()

    await chooseProvider(wrapper, 'aliyun')

    expect(wrapper.find('.provider-hint').text()).toContain('阿里云')
    expect(wrapper.find('.provider-tip').exists()).toBe(false)
    const formText = wrapper.find('.sms-form').text()
    expect(formText).toContain('AccessKey ID')
    expect(formText).toContain('AccessKey Secret')
    expect(formText).toContain('短信签名')
    expect(formText).toContain('模板 Code')

    wrapper.unmount()
  })

  it('切换到自定义网关/华为云展示各自字段', async () => {
    const wrapper = await mountView()

    await chooseProvider(wrapper, 'webhook')
    expect(wrapper.find('.provider-hint').text()).toBe(providers[1].description)
    expect(wrapper.find('.sms-form').text()).toContain('网关地址')

    await chooseProvider(wrapper, 'huawei')
    expect(wrapper.find('.provider-hint').text()).toBe(providers[2].description)
    const formText = wrapper.find('.sms-form').text()
    expect(formText).toContain('AppKey')
    expect(formText).toContain('模板 ID')

    wrapper.unmount()
  })

  it('切回调试模式后恢复调试提示并隐藏凭据表单', async () => {
    const wrapper = await mountView()

    await chooseProvider(wrapper, 'aliyun')
    await chooseProvider(wrapper, 'debug')

    expect(wrapper.findComponent(ElSelect).props('modelValue')).toBe('debug')
    expect(wrapper.find('.provider-hint').text()).toBe(providers[0].description)
    expect(wrapper.find('.provider-tip').exists()).toBe(true)
    expect(wrapper.find('.sms-form').exists()).toBe(false)

    wrapper.unmount()
  })

  it('下拉面板点击后渲染四个选项及说明文案', async () => {
    const wrapper = await mountView()

    await wrapper.find('.provider-select .el-select__wrapper').trigger('click')
    await flushPromises()

    const items = [...document.body.querySelectorAll('.sms-provider-popper .el-select-dropdown__item')]
    expect(items).toHaveLength(4)
    expect(items.map((item) => (item.textContent || '').trim())).toEqual(
      providers.map((row) => `${row.label}${row.description}`)
    )

    wrapper.unmount()
  })
})
