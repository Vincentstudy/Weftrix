import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import DocPreviewDialog from '@/views/chat/components/DocPreviewDialog.vue'

const api = vi.hoisted(() => ({
  previewWorkspaceFile: vi.fn(),
  previewAttachment: vi.fn(),
  fetchWorkspaceFileBlob: vi.fn(),
  downloadWorkspaceFile: vi.fn(),
  downloadAttachment: vi.fn()
}))

vi.mock('@/api/workspace', () => api)

function mountDialog(props: Record<string, unknown>) {
  return mount(DocPreviewDialog, {
    props: { modelValue: true, sessionId: 's1', path: '报告/巡检.pdf', ...props },
    global: { plugins: [ElementPlus] },
    attachTo: document.body
  })
}

beforeEach(() => {
  vi.stubGlobal('URL', {
    ...URL,
    createObjectURL: vi.fn(() => 'blob:mock-pdf'),
    revokeObjectURL: vi.fn()
  })
})

afterEach(() => {
  document.body.innerHTML = ''
  vi.unstubAllGlobals()
})

describe('对话内 PDF 在线预览', () => {
  it('工作区 PDF 用认证请求拉取 blob 后内嵌预览', async () => {
    api.previewWorkspaceFile.mockResolvedValue({
      data: { kind: 'pdf', name: '巡检.pdf', size: 2048 }
    })
    api.fetchWorkspaceFileBlob.mockResolvedValue(new Blob(['%PDF-1.4'], { type: 'application/pdf' }))

    const wrapper = mountDialog({ source: 'workspace' })
    await flushPromises()

    expect(api.fetchWorkspaceFileBlob).toHaveBeenCalledWith('s1', '报告/巡检.pdf')
    const iframe = wrapper.find('iframe.pdf-preview')
    expect(iframe.exists()).toBe(true)
    expect(iframe.attributes('src')).toBe('blob:mock-pdf')
    expect(iframe.attributes('title')).toBe('巡检.pdf')
    wrapper.unmount()
  })

  it('附件 PDF 直接使用公开静态地址', async () => {
    api.previewAttachment.mockResolvedValue({
      data: {
        kind: 'pdf',
        name: '附件.pdf',
        size: 1024,
        url: '/api/files/s1/abc.pdf'
      }
    })

    const wrapper = mountDialog({ source: 'attachment', path: 's1/abc.pdf' })
    await flushPromises()

    expect(api.fetchWorkspaceFileBlob).not.toHaveBeenCalled()
    const iframe = wrapper.find('iframe.pdf-preview')
    expect(iframe.exists()).toBe(true)
    expect(iframe.attributes('src')).toBe('/api/files/s1/abc.pdf')
    wrapper.unmount()
  })

  it('PDF 加载失败时展示兜底提示', async () => {
    api.previewWorkspaceFile.mockResolvedValue({
      data: { kind: 'pdf', name: '巡检.pdf', size: 2048 }
    })
    api.fetchWorkspaceFileBlob.mockRejectedValue(new Error('boom'))

    const wrapper = mountDialog({ source: 'workspace' })
    await flushPromises()

    expect(wrapper.find('iframe.pdf-preview').exists()).toBe(false)
    expect(wrapper.text()).toContain('预览加载失败')
    wrapper.unmount()
  })
})
