import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import ChatInput from '@/views/chat/components/ChatInput.vue'
import MessageList from '@/views/chat/components/MessageList.vue'

const webSearchApi = vi.hoisted(() => ({
  getWebSearchStatus: vi.fn()
}))

vi.mock('@/api/webSearch', () => webSearchApi)

function mountInput() {
  return mount(ChatInput, {
    props: {
      sending: false,
      queued: 0,
      teamEnabled: false,
      teamTrigger: 'button',
      agentAllowed: true
    },
    global: { plugins: [ElementPlus] },
    attachTo: document.body
  })
}

describe('ChatInput · 联网搜索开关', () => {
  beforeEach(() => {
    localStorage.clear()
    document.body.innerHTML = ''
  })

  it('设置已开启时可切换，并在发送时携带 webSearch=true', async () => {
    webSearchApi.getWebSearchStatus.mockResolvedValue({
      data: {
        enabled: true,
        provider: 'duckduckgo',
        provider_label: 'DuckDuckGo',
        configured: true,
        max_results: 5
      }
    })
    const wrapper = mountInput()
    await flushPromises()

    const toggle = wrapper.find('[data-testid="web-search-toggle"]')
    expect(toggle.exists()).toBe(true)
    await toggle.trigger('click')
    expect(toggle.classes()).toContain('active')
    expect(localStorage.getItem('chat.web_search')).toBe('1')

    const textarea = wrapper.find('textarea')
    await textarea.setValue('今天 Kubernetes 最新版本是多少')
    await textarea.trigger('keydown', { key: 'Enter' })

    const emitted = wrapper.emitted('send') as any[]
    expect(emitted).toHaveLength(1)
    expect(emitted[0][0]).toMatchObject({ webSearch: true })
  })

  it('设置未开启时点击不生效，发送时 webSearch=false', async () => {
    webSearchApi.getWebSearchStatus.mockResolvedValue({
      data: {
        enabled: false,
        provider: 'duckduckgo',
        provider_label: 'DuckDuckGo',
        configured: true,
        max_results: 5
      }
    })
    const wrapper = mountInput()
    await flushPromises()

    const toggle = wrapper.find('[data-testid="web-search-toggle"]')
    await toggle.trigger('click')
    expect(toggle.classes()).not.toContain('active')

    const textarea = wrapper.find('textarea')
    await textarea.setValue('你好')
    await textarea.trigger('keydown', { key: 'Enter' })
    const emitted = wrapper.emitted('send') as any[]
    expect(emitted[0][0].webSearch).toBe(false)
  })
})

describe('MessageList · 联网搜索来源', () => {
  it('渲染来源卡片与可点击链接', () => {
    const wrapper = mount(MessageList, {
      props: {
        messages: [
          {
            id: 'm-1',
            role: 'assistant',
            time: '2026-11-15 10:00',
            content_blocks: [
              {
                type: 'web_sources',
                provider: 'DuckDuckGo',
                items: [
                  {
                    title: 'Kubernetes 1.32 发布',
                    url: 'https://k8s.io/blog/1-32',
                    snippet: '新特性说明',
                    source: 'duckduckgo',
                    published_at: '2026-01-02T00:00:00Z'
                  },
                  {
                    title: 'AIOps 趋势',
                    url: 'https://example.com/aiops',
                    snippet: '运维智能化',
                    source: 'duckduckgo'
                  }
                ]
              },
              { type: 'text', text: '根据最新资料…' }
            ]
          } as any
        ],
        sessionId: 'session-1',
        codingMode: false
      },
      global: { plugins: [ElementPlus] }
    })

    expect(wrapper.find('.web-sources').exists()).toBe(true)
    expect(wrapper.text()).toContain('联网搜索来源')
    expect(wrapper.text()).toContain('DuckDuckGo')
    expect(wrapper.text()).toContain('2 条')
    const links = wrapper.findAll('.web-source-item')
    expect(links).toHaveLength(2)
    expect(links[0].attributes('href')).toBe('https://k8s.io/blog/1-32')
    expect(links[0].attributes('target')).toBe('_blank')
  })
})
