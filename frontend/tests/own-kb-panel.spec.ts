import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { nextTick } from 'vue'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import OwnKbPanel from '@/views/settings/components/OwnKbPanel.vue'

const api = vi.hoisted(() => ({
  getOwnKnowledgeMeta: vi.fn(),
  listOwnKnowledgeEmbeddingModels: vi.fn(),
  listOwnKnowledgeBases: vi.fn(),
  createOwnKnowledgeBase: vi.fn(),
  updateOwnKnowledgeBase: vi.fn(),
  deleteOwnKnowledgeBase: vi.fn(),
  listOwnKnowledgeDocuments: vi.fn(),
  uploadOwnKnowledgeDocument: vi.fn(),
  importOwnKnowledgeWebpage: vi.fn(),
  deleteOwnKnowledgeDocument: vi.fn(),
  listOwnKnowledgeChunks: vi.fn(),
  listOwnKnowledgeQaPairs: vi.fn(),
  createOwnKnowledgeQaPair: vi.fn(),
  updateOwnKnowledgeQaPair: vi.fn(),
  deleteOwnKnowledgeQaPair: vi.fn(),
  searchOwnKnowledge: vi.fn()
}))

vi.mock('@/api/ownKb', () => api)

const meta = {
  extensions: ['.txt', '.docx', '.md', '.pdf'],
  max_size_mb: 10,
  chunk_size: 600,
  chunk_overlap: 80,
  parser_engine: 'builtin',
  parser_engine_default: 'builtin',
  parser_engines: [
    {
      value: 'builtin',
      label: '内置解析',
      description: '默认引擎，覆盖全部支持格式',
      file_types: ['txt', 'docx', 'md', 'pdf']
    },
    {
      value: 'deep',
      label: '深度解析',
      description: 'PDF 按文本块坐标重建阅读顺序',
      file_types: ['pdf']
    }
  ],
  kb_types: [
    { value: 'document', label: '文档类型', description: '上传文档自动切片并建立向量索引' },
    { value: 'qa', label: '问答类型', description: '维护问题与标准答案，命中后直接返回答案' }
  ],
  chunk_strategies: [
    { value: 'auto', label: '自动分块', description: '按段落与句子边界递归切分' },
    { value: 'fixed', label: '固定长度', description: '按固定字数切分，适合结构松散的内容' }
  ],
  vision_models: [
    {
      id: 'vlm-1',
      name: 'qwen-vl-max',
      provider: 'dashscope',
      model: 'qwen-vl-max'
    }
  ],
  embedding_models: [
    {
      id: 'model-1',
      name: 'text-embedding-v3',
      provider: 'dashscope',
      model: 'text-embedding-v3',
      is_default: true
    }
  ],
  vector: {
    enabled: true,
    ok: true,
    url: 'http://weaviate.example.com:8086',
    grpc: 'weaviate.example.com:50051',
    message: '已连接（v1.39.2）'
  }
}

const docKb = {
  id: 'kb-doc',
  name: '支付排障手册',
  description: '支付链路常见故障处置',
  enabled: true,
  kb_type: 'document',
  kb_type_label: '文档类型',
  embedding_model_id: 'model-1',
  embedding_model: 'text-embedding-v3',
  has_vector: true,
  created_by: 'admin',
  document_count: 1,
  chunk_count: 12,
  qa_count: 0,
  parser_engine: 'builtin',
  parser_engine_rules: [],
  created_at: '2026-11-10T02:00:00Z',
  updated_at: '2026-11-10T02:00:00Z'
}

const qaKb = {
  ...docKb,
  id: 'kb-qa',
  name: '常见问题速查',
  description: '高频问答',
  kb_type: 'qa',
  kb_type_label: '问答类型',
  document_count: 0,
  chunk_count: 0,
  qa_count: 1
}

const qaPair = {
  id: 'qa-1',
  kb_id: 'kb-qa',
  question: '数据库连接池超时应该怎么排查？',
  answer: '先看连接池活跃数与最大连接数，再检查慢 SQL。',
  created_by: 'admin',
  created_at: '2026-11-10T03:00:00Z',
  updated_at: '2026-11-10T03:00:00Z'
}

function setValue(element: Element | null, value: string) {
  if (!element) throw new Error('元素不存在')
  const target = element as HTMLInputElement | HTMLTextAreaElement
  target.value = value
  target.dispatchEvent(new Event('input', { bubbles: true }))
  target.dispatchEvent(new Event('change', { bubbles: true }))
}

function findButton(text: string): HTMLButtonElement {
  const button = Array.from(document.body.querySelectorAll('button')).find(
    (item) => (item.textContent || '').trim() === text
  )
  if (!button) throw new Error(`未找到按钮：${text}`)
  return button as HTMLButtonElement
}

async function settle() {
  await nextTick()
  await flushPromises()
  await nextTick()
}

async function mountPanel() {
  const wrapper = mount(OwnKbPanel, {
    global: { plugins: [ElementPlus] },
    attachTo: document.body
  })
  await settle()
  return wrapper
}

beforeEach(() => {
  api.getOwnKnowledgeMeta.mockResolvedValue({ data: meta })
  api.listOwnKnowledgeBases.mockResolvedValue({
    data: { knowledge_bases: [docKb, qaKb], total: 2 }
  })
  api.listOwnKnowledgeDocuments.mockResolvedValue({
    data: {
      documents: [
        {
          id: 'doc-1',
          kb_id: 'kb-doc',
          title: '支付排障手册',
          filename: 'pay.docx',
          content_type: 'application/docx',
          size_bytes: 20480,
          char_count: 1200,
          chunk_count: 12,
          status: 'ready',
          error: '',
          vector_status: 'indexed',
          vector_error: '',
          created_by: 'admin',
          created_at: '2026-11-10T02:30:00Z'
        }
      ],
      total: 1
    }
  })
  api.listOwnKnowledgeQaPairs.mockResolvedValue({ data: { qa_pairs: [qaPair], total: 1 } })
  api.listOwnKnowledgeChunks.mockResolvedValue({ data: { chunks: [], total: 0 } })
  api.importOwnKnowledgeWebpage.mockResolvedValue({
    data: { id: 'doc-web', title: '支付网关部署指南', chunk_count: 8, vector_status: 'skipped' }
  })
  api.createOwnKnowledgeBase.mockResolvedValue({
    data: { ...qaKb, id: 'kb-new', name: '新建问答库' }
  })
  api.createOwnKnowledgeQaPair.mockResolvedValue({ data: { ...qaPair, id: 'qa-new' } })
  api.searchOwnKnowledge.mockResolvedValue({
    data: {
      question: '连接池超时',
      hits: [
        {
          chunk_id: 'c1',
          kb_id: 'kb-doc',
          doc_id: 'doc-1',
          doc_title: '支付排障手册',
          filename: 'pay.docx',
          ordinal: 1,
          content: '先看连接池活跃数与最大连接数，再检查慢 SQL 与网络抖动。',
          question: '',
          kb_type: 'document',
          score: 0.83,
          raw_score: 0.83,
          retrieval: 'vector',
          matched_terms: []
        }
      ],
      scanned: 12,
      elapsed_ms: 42,
      mode: 'vector',
      knowledge_bases: [{ id: 'kb-doc', name: '支付排障手册' }]
    }
  })
})

afterEach(() => {
  document.body.innerHTML = ''
  vi.clearAllMocks()
})

describe('自有知识库面板', () => {
  it('展示知识库类型、向量库状态与统计信息', async () => {
    const wrapper = await mountPanel()
    const text = wrapper.text()
    expect(text).toContain('Weaviate · 已连接')
    expect(text).toContain('2 知识库')
    expect(text).toContain('12 切片')
    expect(wrapper.findAll('.kb-card:not(.kb-card-add)')).toHaveLength(2)
    expect(wrapper.find('.ws-tabs').exists()).toBe(false)
    const typeBadges = wrapper.findAll('.kb-type').map((item) => item.text())
    expect(typeBadges).toEqual(['文档', '问答'])
  })

  it('点击知识库卡片进入详情，返回后回到卡片列表', async () => {
    const wrapper = await mountPanel()
    expect(wrapper.findAll('.kb-card:not(.kb-card-add)')).toHaveLength(2)
    expect(wrapper.find('.kb-workspace').exists()).toBe(false)

    await wrapper.findAll('.kb-card:not(.kb-card-add)')[0].trigger('click')
    await settle()
    expect(wrapper.find('.kb-workspace').exists()).toBe(true)
    expect(wrapper.find('.kb-gallery').exists()).toBe(false)

    const backButton = Array.from(wrapper.findAll('button')).find((item) =>
      item.text().includes('全部知识库')
    )
    expect(backButton).toBeTruthy()
    await backButton!.trigger('click')
    await settle()
    expect(wrapper.find('.kb-workspace').exists()).toBe(false)
    expect(wrapper.findAll('.kb-card:not(.kb-card-add)')).toHaveLength(2)
  })

  it('文档类型知识库展示文档/上传/检索三个页签', async () => {
    const wrapper = await mountPanel()
    await wrapper.findAll('.kb-card:not(.kb-card-add)')[0].trigger('click')
    await settle()
    const tabs = wrapper.findAll('.ws-tab').map((item) => item.text())
    expect(tabs[0]).toContain('文档管理')
    expect(tabs[1]).toContain('上传文档')
    expect(tabs[2]).toContain('检索测试')
    expect(wrapper.text()).toContain('已向量化')
    expect(wrapper.text()).toContain('text-embedding-v3')
  })

  it('问答类型知识库展示问答管理页签并加载问答对', async () => {
    const wrapper = await mountPanel()
    await wrapper.findAll('.kb-card:not(.kb-card-add)')[1].trigger('click')
    await settle()
    const tabs = wrapper.findAll('.ws-tab').map((item) => item.text())
    expect(tabs[0]).toContain('问答管理')
    expect(tabs[1]).toContain('检索测试')
    expect(tabs.some((item) => item.includes('上传文档'))).toBe(false)
    expect(wrapper.text()).toContain('数据库连接池超时应该怎么排查？')
  })

  it('新建知识库时可选择问答类型与嵌入模型', async () => {
    const wrapper = await mountPanel()
    const createButton = Array.from(wrapper.findAll('button')).find((item) =>
      item.text().includes('新建知识库')
    )
    await createButton!.trigger('click')
    await settle()

    const typeCards = Array.from(document.body.querySelectorAll('.type-card'))
    expect(typeCards).toHaveLength(2)
    expect(typeCards[0].textContent).toContain('文档类型')
    expect(typeCards[1].textContent).toContain('问答类型')

    ;(typeCards[1] as HTMLButtonElement).click()
    await settle()
    setValue(document.body.querySelector('input[placeholder="例如：支付服务排障手册"]'), '新建问答库')
    await settle()

    findButton('创建').click()
    await settle()

    expect(api.createOwnKnowledgeBase).toHaveBeenCalledTimes(1)
    expect(api.createOwnKnowledgeBase).toHaveBeenCalledWith(
      expect.objectContaining({
        name: '新建问答库',
        kb_type: 'qa',
        embedding_model_id: 'model-1'
      })
    )
  })

  it('可在问答类型知识库中新增问答对', async () => {
    const wrapper = await mountPanel()
    await wrapper.findAll('.kb-card:not(.kb-card-add)')[1].trigger('click')
    await settle()

    const addButton = Array.from(wrapper.findAll('button')).find((item) =>
      item.text().includes('新增问答')
    )
    await addButton!.trigger('click')
    await settle()

    setValue(
      document.body.querySelector('textarea[placeholder="例如：数据库连接池超时应该怎么排查？"]'),
      '磁盘告警怎么处理'
    )
    setValue(
      document.body.querySelector(
        'textarea[placeholder="填写标准处置步骤或口径，检索命中后会直接返回这段内容"]'
      ),
      '先确认使用率，再清理日志。'
    )
    await settle()
    findButton('保存').click()
    await settle()

    expect(api.createOwnKnowledgeQaPair).toHaveBeenCalledWith('kb-qa', {
      question: '磁盘告警怎么处理',
      answer: '先确认使用率，再清理日志。'
    })
  })

  it('检索测试展示向量检索结果与相似度', async () => {
    const wrapper = await mountPanel()
    await wrapper.findAll('.kb-card:not(.kb-card-add)')[0].trigger('click')
    await settle()
    const searchTab = wrapper.findAll('.ws-tab').find((item) => item.text().includes('检索测试'))
    await searchTab!.trigger('click')
    await settle()

    setValue(
      document.body.querySelector(
        'textarea[placeholder="输入一个运维问题，例如：数据库连接池超时怎么排查"]'
      ),
      '连接池超时'
    )
    await settle()
    const searchButton = Array.from(wrapper.findAll('button')).find((item) =>
      item.text().includes('开始检索')
    )
    await searchButton!.trigger('click')
    await settle()

    expect(api.searchOwnKnowledge).toHaveBeenCalledWith('连接池超时', ['kb-doc'], 5)
    const text = wrapper.text()
    expect(text).toContain('向量检索')
    expect(text).toContain('先看连接池活跃数与最大连接数')
    expect(text).toContain('0.83')
  })

  it('上传文档：选择文件弹出设置对话框，解析设置预填默认值并可覆盖', async () => {
    const wrapper = await mountPanel()
    await wrapper.findAll('.kb-card:not(.kb-card-add)')[0].trigger('click')
    await settle()
    const uploadTab = wrapper.findAll('.ws-tab').find((item) => item.text().includes('上传文档'))
    await uploadTab!.trigger('click')
    await settle()

    // 初始无对话框，页签上没有常驻的解析设置
    expect(wrapper.find('.upload-dialog').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('待上传文件')

    const fakeFile = new File(['# 测试文档\n部署手册内容'], '部署手册.md', { type: 'text/markdown' })
    // 点击「添加文档」下拉按钮，选择「上传文档」菜单项
    const addButton = Array.from(wrapper.findAll('button')).find((item) =>
      item.text().includes('添加文档')
    )
    await addButton!.trigger('click')
    await settle()
    const menuItem = Array.from(document.body.querySelectorAll('.el-dropdown-menu__item')).find(
      (item) => (item.textContent || '').trim() === '上传文档'
    ) as HTMLElement
    expect(menuItem).toBeTruthy()
    menuItem.click()
    await settle()

    // 向隐藏的文件输入框写入文件并触发 change，模拟选择文件
    const fileInput = wrapper.find('input[type="file"]').element as HTMLInputElement
    Object.defineProperty(fileInput, 'files', { value: [fakeFile] })
    fileInput.dispatchEvent(new Event('change'))
    await settle()

    // 选择文件后弹出「上传文档设置」对话框，解析设置预填知识库默认值
    expect(document.body.querySelector('.upload-dialog')).toBeTruthy()
    expect(document.body.textContent).toContain('上传文档设置')
    expect(document.body.textContent).toContain('待上传文件（1）')
    expect(document.body.textContent).toContain('部署手册.md')
    expect(document.body.textContent).toContain('解析设置')

    const sizeInput = document.body.querySelector(
      '.upload-dialog .el-input-number input'
    ) as HTMLInputElement
    setValue(sizeInput, '1024')
    await settle()

    api.uploadOwnKnowledgeDocument.mockResolvedValue({
      data: { id: 'doc-new', title: '部署手册', chunk_count: 3, vector_status: 'indexed' }
    })
    document.body.querySelector<HTMLButtonElement>('.upload-dialog .upload-confirm')!.click()
    await settle()

    expect(api.uploadOwnKnowledgeDocument).toHaveBeenCalledTimes(1)
    expect(api.uploadOwnKnowledgeDocument).toHaveBeenCalledWith(
      'kb-doc',
      expect.any(File),
      expect.objectContaining({
        chunkSize: 1024,
        chunkOverlap: 80,
        chunkStrategy: 'auto'
      })
    )
  })

  it('导入网页：填写地址后提交并沿用知识库默认分块设置', async () => {
    const wrapper = await mountPanel()
    await wrapper.findAll('.kb-card:not(.kb-card-add)')[0].trigger('click')
    await settle()
    const uploadTab = wrapper.findAll('.ws-tab').find((item) => item.text().includes('上传文档'))
    await uploadTab!.trigger('click')
    await settle()

    // 上传页签不再显示「分块设置与解析引擎」区块
    expect(wrapper.text()).not.toContain('分块设置与解析引擎')

    // 通过「添加文档」下拉选择「导入网页」，出现地址输入行
    const addButton = Array.from(wrapper.findAll('button')).find((item) =>
      item.text().includes('添加文档')
    )
    await addButton!.trigger('click')
    await settle()
    const menuItem = Array.from(document.body.querySelectorAll('.el-dropdown-menu__item')).find(
      (item) => (item.textContent || '').trim() === '导入网页'
    ) as HTMLElement
    expect(menuItem).toBeTruthy()
    menuItem.click()
    await settle()

    const urlInput = () =>
      document.body.querySelector('input[placeholder="https://example.com/docs/page.html"]')
    setValue(urlInput(), 'docs.example.com/guide')
    await settle()
    findButton('导入网页').click()
    await settle()
    // 非 http(s) 地址直接拦截，不发起请求
    expect(api.importOwnKnowledgeWebpage).not.toHaveBeenCalled()

    setValue(urlInput(), 'https://docs.example.com/guide')
    await settle()
    findButton('导入网页').click()
    await settle()

    expect(api.importOwnKnowledgeWebpage).toHaveBeenCalledTimes(1)
    expect(api.importOwnKnowledgeWebpage).toHaveBeenCalledWith('kb-doc', {
      url: 'https://docs.example.com/guide'
    })
  })

  it('解析设置页签：修改全局解析配置并保存到知识库', async () => {
    const wrapper = await mountPanel()
    await wrapper.findAll('.kb-card:not(.kb-card-add)')[0].trigger('click')
    await settle()
    const settingsTab = wrapper.findAll('.ws-tab').find((item) => item.text().includes('解析设置'))
    expect(settingsTab).toBeTruthy()
    await settingsTab!.trigger('click')
    await settle()

    expect(wrapper.text()).toContain('全局解析设置')
    expect(wrapper.text()).toContain('解析引擎')
    expect(wrapper.text()).toContain('为不同文件类型选择解析方式，未配置的类型使用内置解析')
    expect(wrapper.text()).toContain('PDF 文档')
    expect(wrapper.text()).toContain('.pdf')
    expect(wrapper.text()).toContain('Word 文档')
    expect(wrapper.text()).toContain('分块分隔符')
    expect(wrapper.text()).toContain('图像处理')
    const pdfRow = wrapper
      .findAll('.parser-routing-row')
      .find((row) => row.text().includes('PDF 文档'))
    expect(pdfRow).toBeTruthy()
    // 未配置时展示默认内置解析
    expect(pdfRow!.text()).toContain('内置解析（默认）')
    // 为 PDF 选择深度解析，保存时写入文件类型规则
    pdfRow!.findComponent({ name: 'ElSelect' }).vm.$emit('update:modelValue', 'deep')
    await settle()
    // 分块策略
    const strategyField = wrapper
      .findAll('.settings-panel-grid .setting-field')
      .find((field) => field.text().includes('分块策略'))
    expect(strategyField).toBeTruthy()
    strategyField!.findComponent({ name: 'ElSelect' }).vm.$emit('update:modelValue', 'fixed')
    await settle()

    // 预填默认分块大小与重叠
    const numberInputs = wrapper.findAll('.settings-panel-grid .el-input-number input')
    expect(numberInputs).toHaveLength(2)
    expect((numberInputs[0].element as HTMLInputElement).value).toBe('600')
    expect((numberInputs[1].element as HTMLInputElement).value).toBe('80')

    api.updateOwnKnowledgeBase.mockResolvedValue({ data: { ...docKb, chunk_size: 1024 } })
    setValue(numberInputs[0].element as HTMLInputElement, '1024')
    setValue(numberInputs[1].element as HTMLInputElement, '150')
    await settle()

    // 分块分隔符多选
    const separatorSelect = wrapper.find('.separator-select')
    expect(separatorSelect.exists()).toBe(true)
    separatorSelect.findComponent({ name: 'ElSelect' }).vm.$emit('update:modelValue', ['\n\n', '。'])
    await settle()

    // 图像处理开关 + 视觉模型
    const multimodalSection = wrapper
      .findAll('.settings-section')
      .find((section) => section.text().includes('图像处理'))
    expect(multimodalSection).toBeTruthy()
    multimodalSection!.findComponent({ name: 'ElSwitch' }).vm.$emit('update:modelValue', true)
    await settle()
    const visionSelect = multimodalSection!.find('.multimodal-select')
    expect(visionSelect.exists()).toBe(true)
    visionSelect.findComponent({ name: 'ElSelect' }).vm.$emit('update:modelValue', 'vlm-1')
    await settle()

    const saveButton = Array.from(wrapper.findAll('button')).find((item) =>
      item.text().includes('保存设置')
    )
    await saveButton!.trigger('click')
    await settle()

    expect(api.updateOwnKnowledgeBase).toHaveBeenCalledWith(
      'kb-doc',
      expect.objectContaining({
        chunk_size: 1024,
        chunk_overlap: 150,
        chunk_strategy: 'fixed',
        separators: ['\n\n', '。'],
        parser_engine_rules: [{ file_types: ['pdf'], engine: 'deep' }],
        enable_multimodal: true,
        vlm_model_id: 'vlm-1'
      })
    )
  })
})
