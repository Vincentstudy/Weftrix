import { mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { beforeEach, describe, expect, it } from 'vitest'

import ChatInput from '@/views/chat/components/ChatInput.vue'
import MessageList from '@/views/chat/components/MessageList.vue'

function assistantMessage(block: Record<string, any>) {
  return {
    id: 'm-1',
    role: 'assistant',
    time: '2026-11-15 10:00',
    content_blocks: [block]
  }
}

describe('MessageList · Chat 模式切换建议', () => {
  it('渲染建议卡片并在点击时抛出切换/继续 Chat 事件', async () => {
    const block = {
      type: 'mode_suggestion',
      reason: '需要保存报告文件',
      category: 'file_write',
      text: '帮我写一份巡检报告并保存到 report.md',
      status: 'pending'
    }
    const wrapper = mount(MessageList, {
      props: {
        messages: [assistantMessage(block) as any],
        sessionId: 'session-1',
        codingMode: false
      },
      global: { plugins: [ElementPlus] }
    })

    expect(wrapper.find('.mode-suggest-card').exists()).toBe(true)
    expect(wrapper.text()).toContain('建议切换到 Agent 模式')
    expect(wrapper.text()).toContain('需要保存报告文件')
    expect(wrapper.text()).toContain('file_write')

    const buttons = wrapper.findAll('.mode-suggest-actions button')
    expect(buttons).toHaveLength(2)
    await buttons[0].trigger('click')
    await buttons[1].trigger('click')

    const emitted = wrapper.emitted('mode-suggestion') as any[]
    expect(emitted).toHaveLength(2)
    expect(emitted[0][0]).toMatchObject({ type: 'mode_suggestion' })
    expect(emitted[0][1]).toBe('switch')
    expect(emitted[1][1]).toBe('chat')
  })

  it('已选择后不再显示操作按钮', () => {
    const wrapper = mount(MessageList, {
      props: {
        messages: [
          assistantMessage({
            type: 'mode_suggestion',
            reason: '需要执行命令',
            category: 'shell',
            text: '重启服务',
            status: 'switched'
          }) as any
        ],
        sessionId: 'session-1',
        codingMode: false
      },
      global: { plugins: [ElementPlus] }
    })

    expect(wrapper.find('.mode-suggest-card').exists()).toBe(true)
    expect(wrapper.text()).toContain('已切换到 Agent')
    expect(wrapper.find('.mode-suggest-actions').exists()).toBe(false)
  })
})

describe('ChatInput · 助手模式', () => {
  beforeEach(() => {
    localStorage.clear()
    document.body.innerHTML = ''
  })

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

  it('切到 Chat 后回车发送，payload 携带 mode=chat 且不弹关键词对话框', async () => {
    const wrapper = mountInput()
    const chatBtn = wrapper.find('[data-testid="mode-chat"]')
    expect(chatBtn.exists()).toBe(true)
    await chatBtn.trigger('click')
    expect(chatBtn.classes()).toContain('active')

    const textarea = wrapper.find('textarea')
    await textarea.setValue('帮我写一份巡检报告并保存到 report.md')
    await textarea.trigger('keydown', { key: 'Enter' })

    const emitted = wrapper.emitted('send') as any[]
    expect(emitted).toHaveLength(1)
    expect(emitted[0][0]).toMatchObject({ mode: 'chat', text: '帮我写一份巡检报告并保存到 report.md' })
    // 旧的关键词弹窗已移除：Chat 模式下不再出现 MessageBox
    expect(document.body.textContent).not.toContain('切换到 Agent 模式')
  })

  it('默认 Agent，点击 Chat 按钮后切换并保持', async () => {
    const wrapper = mountInput()
    expect(wrapper.find('[data-testid="mode-agent"]').classes()).toContain('active')
    await wrapper.find('[data-testid="mode-chat"]').trigger('click')
    expect(wrapper.find('[data-testid="mode-chat"]').classes()).toContain('active')
    expect(wrapper.find('[data-testid="mode-agent"]').classes()).not.toContain('active')
    expect(localStorage.getItem('chat.assistant_mode')).toBe('chat')
  })
})
