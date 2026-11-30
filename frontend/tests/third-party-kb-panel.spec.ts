import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus, { ElMessageBox } from 'element-plus'
import { nextTick } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import ThirdPartyKbPanel from '@/views/settings/components/ThirdPartyKbPanel.vue'

const api = vi.hoisted(() => ({
  listKnowledgeBaseProviders: vi.fn(),
  fetchKnowledgeBaseDatasets: vi.fn(),
  listThirdPartyKnowledgeBases: vi.fn(),
  createThirdPartyKnowledgeBase: vi.fn(),
  updateThirdPartyKnowledgeBase: vi.fn(),
  deleteThirdPartyKnowledgeBase: vi.fn(),
  revealThirdPartyKnowledgeBaseKey: vi.fn()
}))

vi.mock('@/api/knowledgeBase', () => api)

const providers = [
  {
    provider: 'auto',
    label: '自动识别',
    description: '只需填写服务地址与 API Key，平台自动识别 RAGFlow / Dify / WeKnora',
    base_url_hint: 'http://host 或完整的 API 地址',
    api_key_hint: '对应知识库平台的 API Key',
    dataset_label: '知识库'
  },
  {
    provider: 'ragflow',
    label: 'RAGFlow',
    description: '开源 RAG 引擎',
    base_url_hint: 'http://ragflow.example.com',
    api_key_hint: 'RAGFlow API Key',
    dataset_label: '知识库'
  },
  {
    provider: 'dify',
    label: 'Dify',
    description: 'LLM 应用平台',
    base_url_hint: 'http://dify.example.com/v1',
    api_key_hint: 'Dify Dataset API Key',
    dataset_label: '数据集'
  },
  {
    provider: 'weknora',
    label: 'WeKnora',
    description: '腾讯知识库',
    base_url_hint: 'http://weknora.example.com/api/v1',
    api_key_hint: 'WeKnora API Key',
    dataset_label: '知识库'
  }
]

function makeItem(overrides: Record<string, unknown> = {}) {
  return {
    id: 'tp-1',
    name: '运维知识库',
    enabled: true,
    provider: 'ragflow',
    provider_label: 'RAGFlow',
    base_url: 'http://ragflow.local',
    api_key: 'ragf****1234',
    has_api_key: true,
    dataset_id: 'd1',
    dataset_name: '运维知识库',
    top_k: 5,
    score_threshold: 0,
    timeout_s: 20,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
    ...overrides
  }
}

function setValue(element: HTMLInputElement | null, value: string) {
  if (!element) throw new Error('输入框不存在')
  element.value = value
  element.dispatchEvent(new Event('input', { bubbles: true }))
  element.dispatchEvent(new Event('change', { bubbles: true }))
}

async function settle() {
  await nextTick()
  await flushPromises()
  await nextTick()
}

/** el-dialog 默认 teleport 到 body，这里统一在 body 上查询弹窗元素 */
function dialogEl(): HTMLElement | null {
  return document.body.querySelector('.el-dialog')
}

function dialogInput(placeholder: string): HTMLInputElement | null {
  const scope = dialogEl() || document.body
  return (
    (Array.from(scope.querySelectorAll('input')).find((input) =>
      (input.placeholder || '').includes(placeholder)
    ) as HTMLInputElement | undefined) || null
  )
}

function dialogButton(text: string) {
  const scope = dialogEl() || document.body
  const button = Array.from(scope.querySelectorAll('button')).find((item) =>
    (item.textContent || '').includes(text)
  )
  if (!button) throw new Error(`弹窗中未找到按钮：${text}`)
  return button as HTMLButtonElement
}

async function mountPanel(items: ReturnType<typeof makeItem>[] = []) {
  api.listThirdPartyKnowledgeBases.mockResolvedValue({ data: items })
  const wrapper = mount(ThirdPartyKbPanel, {
    global: { plugins: [ElementPlus] },
    attachTo: document.body
  })
  await settle()
  return wrapper
}

beforeEach(() => {
  api.listKnowledgeBaseProviders.mockResolvedValue({ data: providers })
  api.fetchKnowledgeBaseDatasets.mockResolvedValue({
    data: {
      datasets: [
        {
          id: 'd1',
          name: '运维知识库',
          description: '告警处置与运维手册',
          document_count: 3,
          chunk_count: 120
        }
      ],
      total: 1,
      provider: 'ragflow',
      provider_label: 'RAGFlow'
    }
  })
  api.createThirdPartyKnowledgeBase.mockResolvedValue({ data: makeItem() })
  api.updateThirdPartyKnowledgeBase.mockResolvedValue({ data: makeItem() })
  api.deleteThirdPartyKnowledgeBase.mockResolvedValue({ data: null })
  api.revealThirdPartyKnowledgeBaseKey.mockResolvedValue({
    data: { api_key: 'ragflow-secret-1234' }
  })
})

afterEach(() => {
  document.body.innerHTML = ''
  vi.restoreAllMocks()
  vi.clearAllMocks()
})

describe('第三方知识库面板', () => {
  it('无连接时展示空状态与「添加第三方知识库」按钮，不渲染表单', async () => {
    const wrapper = await mountPanel()
    expect(wrapper.find('.tp-empty').exists()).toBe(true)
    expect(wrapper.text()).toContain('还没有第三方知识库')
    expect(wrapper.find('.tp-head').text()).toContain('添加第三方知识库')
    // 弹窗未打开时不渲染任何输入框
    expect(dialogEl()).toBeNull()
  })

  it('已有连接时渲染卡片，展示服务商、数据集与启停状态', async () => {
    const wrapper = await mountPanel([makeItem()])
    const cards = wrapper.findAll('.tp-card')
    expect(cards).toHaveLength(1)

    const card = cards[0]
    expect(card.find('.tp-badge--ragflow').exists()).toBe(true)
    expect(card.text()).toContain('运维知识库')
    expect(card.text()).toContain('RAGFlow')
    expect(card.text()).toContain('http://ragflow.local')
    expect(card.find('.tp-status').text()).toBe('已启用')
    expect(wrapper.find('.tp-empty').exists()).toBe(false)
  })

  it('点击「添加第三方知识库」打开弹窗，填写并拉取列表后保存', async () => {
    const wrapper = await mountPanel()
    await wrapper.find('.tp-head button').trigger('click')
    await settle()

    expect(dialogEl()).not.toBeNull()
    expect(dialogEl()?.textContent).toContain('添加第三方知识库')

    setValue(dialogInput('http://host 或完整的 API 地址'), 'http://ragflow.local')
    setValue(dialogInput('对应知识库平台的 API Key'), 'ragflow-key')
    await settle()

    dialogButton('拉取列表').click()
    await settle()

    expect(api.fetchKnowledgeBaseDatasets).toHaveBeenCalledWith({
      provider: 'auto',
      base_url: 'http://ragflow.local',
      api_key: 'ragflow-key',
      timeout_s: 20
    })

    dialogButton('保存').click()
    await settle()

    expect(api.createThirdPartyKnowledgeBase).toHaveBeenCalledTimes(1)
    expect(api.createThirdPartyKnowledgeBase).toHaveBeenCalledWith(
      expect.objectContaining({
        provider: 'ragflow',
        base_url: 'http://ragflow.local',
        api_key: 'ragflow-key',
        dataset_id: 'd1',
        dataset_name: '运维知识库'
      })
    )
  })

  it('编辑已有连接时回填信息，API Key 留空表示沿用已保存密钥', async () => {
    const wrapper = await mountPanel([makeItem()])
    const card = wrapper.find('.tp-card')

    const editButton = Array.from(card.findAll('button')).find((item) =>
      item.text().includes('编辑')
    )
    if (!editButton) throw new Error('未找到编辑按钮')
    await editButton.trigger('click')
    await settle()

    expect(dialogEl()).not.toBeNull()
    expect(dialogEl()?.textContent).toContain('编辑第三方知识库')
    expect(dialogInput('已保存：')).not.toBeNull()

    dialogButton('保存').click()
    await settle()

    expect(api.updateThirdPartyKnowledgeBase).toHaveBeenCalledWith(
      'tp-1',
      expect.objectContaining({
        provider: 'ragflow',
        base_url: 'http://ragflow.local',
        api_key: '',
        dataset_id: 'd1'
      })
    )
  })

  it('编辑时点击眼睛可明文查看已保存密钥，再次点击恢复掩码', async () => {
    const wrapper = await mountPanel([makeItem()])
    const editButton = Array.from(wrapper.find('.tp-card').findAll('button')).find((item) =>
      item.text().includes('编辑')
    )
    if (!editButton) throw new Error('未找到编辑按钮')
    await editButton.trigger('click')
    await settle()

    const eye = dialogEl()?.querySelector('.tp-key-toggle') as HTMLElement
    expect(eye).not.toBeNull()

    eye.click()
    await settle()

    expect(api.revealThirdPartyKnowledgeBaseKey).toHaveBeenCalledWith('tp-1')
    const input = dialogInput('已保存：') as HTMLInputElement
    expect(input.type).toBe('text')
    expect(input.value).toBe('ragflow-secret-1234')

    eye.click()
    await settle()

    expect(input.type).toBe('password')
    expect(input.value).toBe('')
  })

  it('切换卡片开关会调用更新接口并保留已保存密钥', async () => {
    const wrapper = await mountPanel([makeItem()])
    await wrapper.find('.tp-card .el-switch').trigger('click')
    await settle()

    expect(api.updateThirdPartyKnowledgeBase).toHaveBeenCalledWith(
      'tp-1',
      expect.objectContaining({ enabled: false, api_key: '' })
    )
    expect(wrapper.find('.tp-card .tp-status').text()).toBe('已停用')
  })

  it('删除连接前二次确认，确认后调用删除接口', async () => {
    vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never)
    const wrapper = await mountPanel([makeItem()])

    const deleteButton = Array.from(wrapper.find('.tp-card').findAll('button')).find((item) =>
      item.text().includes('删除')
    )
    if (!deleteButton) throw new Error('未找到删除按钮')
    await deleteButton.trigger('click')
    await settle()

    expect(ElMessageBox.confirm).toHaveBeenCalledTimes(1)
    expect(api.deleteThirdPartyKnowledgeBase).toHaveBeenCalledWith('tp-1')
  })
})
