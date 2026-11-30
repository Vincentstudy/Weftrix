<template>
  <el-dialog
    :model-value="modelValue"
    class="doc-preview-dialog"
    width="min(1040px, 94vw)"
    top="5vh"
    destroy-on-close
    @update:model-value="emit('update:modelValue', $event)"
  >
    <template #header>
      <div class="doc-preview-head">
        <span class="doc-preview-icon" :class="preview?.kind ?? ''">
          <svg v-if="preview?.kind !== 'excel'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7">
            <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
            <path d="M14 2v6h6M8 13h8M8 17h6" />
          </svg>
          <svg v-else viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7">
            <rect x="3" y="3" width="18" height="18" rx="2" />
            <path d="M3 9h18M3 15h18M9 3v18M15 3v18" />
          </svg>
        </span>
        <div class="doc-preview-title">
          <span class="doc-preview-name">{{ displayName }}</span>
          <span class="doc-preview-sub">
            {{ kindLabel }}<template v-if="fileSize"> · {{ fileSize }}</template>
            <template v-if="preview?.truncated"> · 内容过长，仅展示部分</template>
          </span>
        </div>
      </div>
    </template>

    <div v-loading="loading" class="doc-preview-body">
      <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon />

      <template v-else-if="preview">
        <!-- Word：后端已转义，仅做展示 -->
        <div v-if="preview.kind === 'word'" class="word-preview" v-html="preview.html"></div>

        <!-- Excel：多 sheet 表格 -->
        <el-tabs
          v-else-if="preview.kind === 'excel'"
          v-model="activeSheet"
          type="border-card"
          class="excel-preview"
        >
          <el-tab-pane
            v-for="sheet in preview.sheets"
            :key="sheet.name"
            :label="`${sheet.name}（${sheet.total_rows} 行）`"
            :name="sheet.name"
          >
            <div class="excel-scroll">
              <table v-if="sheet.rows.length" class="excel-table">
                <tbody>
                  <tr v-for="(row, r) in sheet.rows" :key="r" :class="{ 'is-head': r === 0 }">
                    <td v-for="(cell, c) in row" :key="c">{{ cell }}</td>
                  </tr>
                </tbody>
              </table>
              <el-empty v-else description="空工作表" :image-size="72" />
            </div>
            <div v-if="sheet.truncated" class="excel-tip">
              仅展示前 {{ sheet.rows.length }} 行 × {{ sheet.total_cols }} 列，完整数据请下载查看
            </div>
          </el-tab-pane>
        </el-tabs>

        <!-- PDF：交给浏览器内置阅读器（工作区文件先用认证请求拉取 blob） -->
        <iframe
          v-else-if="preview.kind === 'pdf' && pdfSrc"
          class="pdf-preview"
          :src="pdfSrc"
          :title="displayName"
        >
        </iframe>
        <div v-else-if="preview.kind === 'pdf'" class="pdf-fallback">
          <el-empty description="PDF 加载失败，请下载后查看" :image-size="88" />
        </div>

        <!-- PPT：按幻灯片卡片渲染 -->
        <div v-else-if="preview.kind === 'ppt'" class="ppt-preview">
          <div class="ppt-toolbar">
            <span>共 {{ preview.total }} 页</span>
            <span v-if="preview.truncated" class="ppt-tip">（仅展示前 {{ preview.slides.length }} 页）</span>
          </div>
          <div class="ppt-stage">
            <div v-for="slide in preview.slides" :key="slide.index" class="ppt-slide">
              <span class="ppt-index">{{ slide.index }}</span>
              <h3 class="ppt-slide-title">{{ slide.title || '（无标题）' }}</h3>
              <ul v-if="slide.lines.length" class="ppt-slide-body">
                <li
                  v-for="(line, i) in slide.lines"
                  :key="i"
                  :style="{ paddingLeft: `${line.level * 18}px` }"
                >
                  {{ line.text }}
                </li>
              </ul>
            </div>
          </div>
        </div>

        <!-- 纯文本 -->
        <pre v-else-if="preview.kind === 'text'" class="text-preview">{{ preview.text }}</pre>

        <!-- 不支持的类型 -->
        <el-empty
          v-else
          :description="preview.kind === 'unsupported' ? preview.message : '该文件暂不支持在线预览'"
          :image-size="88"
        />
      </template>
    </div>

    <template #footer>
      <div class="doc-preview-footer">
        <el-button @click="emit('update:modelValue', false)">关闭</el-button>
        <el-button type="primary" :loading="downloading" @click="download">
          <el-icon><Download /></el-icon>
          <span>下载文件</span>
        </el-button>
      </div>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { Download } from '@element-plus/icons-vue'
import {
  downloadAttachment,
  downloadWorkspaceFile,
  fetchWorkspaceFileBlob,
  previewAttachment,
  previewWorkspaceFile,
  type WorkspacePreview
} from '@/api/workspace'
import { downloadKbDocument, fetchKbDocumentBlob, previewKbDocument } from '@/api/ownKb'

const props = defineProps<{
  modelValue: boolean
  /** workspace：模型产物；attachment：用户上传的附件；kb：知识库文档原文 */
  source?: 'workspace' | 'attachment' | 'kb'
  sessionId: string
  path: string
  filename?: string
  /** source=kb 时的知识库文档 id */
  docId?: string
}>()

const emit = defineEmits<{
  (e: 'update:modelValue', value: boolean): void
}>()

const loading = ref(false)
const downloading = ref(false)
const error = ref('')
const preview = ref<WorkspacePreview | null>(null)
const activeSheet = ref('')
/** 工作区 PDF 的本地 blob 地址（附件直接用公开静态地址） */
const pdfBlobUrl = ref('')

const pdfSrc = computed(() => {
  if (preview.value?.kind !== 'pdf') return ''
  return preview.value.url || pdfBlobUrl.value
})

const displayName = computed(() => props.filename || props.path.split('/').pop() || '文件预览')
const fileSize = computed(() => {
  const size = preview.value?.size
  if (!size) return ''
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / 1024 / 1024).toFixed(2)} MB`
})
const kindLabel = computed(() => {
  const kind = preview.value?.kind
  if (kind === 'word') return 'Word 文档'
  if (kind === 'excel') return 'Excel 工作簿'
  if (kind === 'ppt') return 'PPT 演示文稿'
  if (kind === 'text') return '文本文件'
  if (kind === 'pdf') return 'PDF 文档'
  return '文件预览'
})

function releasePdfBlob() {
  if (pdfBlobUrl.value) {
    URL.revokeObjectURL(pdfBlobUrl.value)
    pdfBlobUrl.value = ''
  }
}

async function load() {
  loading.value = true
  error.value = ''
  preview.value = null
  releasePdfBlob()
  try {
    let res
    if (props.source === 'kb') {
      // 知识库文档原文：按 doc_id 预览（docx→HTML / pdf 元数据 / 文本等）
      if (!props.docId) {
        error.value = '缺少文档 ID，无法预览'
        return
      }
      res = await previewKbDocument(props.docId)
    } else if (props.source === 'attachment') {
      res = await previewAttachment(props.sessionId, props.path)
    } else {
      res = await previewWorkspaceFile(props.sessionId, props.path)
    }
    preview.value = res.data
    if (res.data.kind === 'excel' && res.data.sheets.length) {
      activeSheet.value = res.data.sheets[0].name
    }
    if (res.data.kind === 'pdf' && !res.data.url) {
      // 原文需要带认证头获取，再转成本地 blob 交给浏览器阅读器
      const blob =
        props.source === 'kb'
          ? await fetchKbDocumentBlob(props.docId ?? '')
          : await fetchWorkspaceFileBlob(props.sessionId, props.path)
      pdfBlobUrl.value = URL.createObjectURL(blob)
    }
  } catch {
    error.value = '预览加载失败，请稍后重试或下载查看'
  } finally {
    loading.value = false
  }
}

onBeforeUnmount(releasePdfBlob)

watch(
  () => [props.modelValue, props.path, props.sessionId, props.source, props.docId],
  ([visible]) => {
    if (visible) load()
  },
  { immediate: true }
)

async function download() {
  downloading.value = true
  try {
    if (props.source === 'kb') {
      await downloadKbDocument(props.docId ?? '', props.filename || displayName.value)
    } else if (props.source === 'attachment') {
      downloadAttachment(props.path, props.filename)
    } else {
      await downloadWorkspaceFile(props.sessionId, props.path)
    }
  } catch {
    ElMessage.error('文件下载失败，请稍后重试')
  } finally {
    downloading.value = false
  }
}
</script>

<style scoped lang="scss">
.doc-preview-head {
  display: flex;
  align-items: center;
  gap: 12px;
}

.doc-preview-icon {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 40px;
  height: 40px;
  color: #fff;
  background: linear-gradient(135deg, #6366f1, #a855f7);
  border-radius: 12px;
  box-shadow: 0 6px 16px rgb(99 102 241 / 25%);

  svg {
    width: 21px;
    height: 21px;
  }

  &.excel {
    background: linear-gradient(135deg, #10b981, #059669);
    box-shadow: 0 6px 16px rgb(16 185 129 / 25%);
  }

  &.pdf {
    background: linear-gradient(135deg, #f87171, #dc2626);
    box-shadow: 0 6px 16px rgb(220 38 38 / 25%);
  }

  &.ppt {
    background: linear-gradient(135deg, #f97316, #ea580c);
    box-shadow: 0 6px 16px rgb(234 88 12 / 25%);
  }
}

/* PDF 内嵌预览 */
.pdf-preview {
  width: 100%;
  height: 66vh;
  border: 1px solid rgb(148 163 184 / 22%);
  border-radius: 10px;
}

.pdf-fallback {
  padding: 40px 0;
}

.doc-preview-title {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.doc-preview-name {
  overflow: hidden;
  font-size: 15px;
  font-weight: 600;
  color: #0f172a;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.doc-preview-sub {
  font-size: 12px;
  color: #94a3b8;
}

.doc-preview-body {
  min-height: 220px;
  max-height: 68vh;
  overflow: auto;
}

/* Word 预览 */
.word-preview {
  padding: 28px 34px;
  font-size: 14px;
  line-height: 1.85;
  color: #1f2937;
  background: #fff;
  border: 1px solid rgb(148 163 184 / 18%);
  border-radius: 10px;
  box-shadow: 0 1px 3px rgb(15 23 42 / 4%);

  :deep(h1),
  :deep(h2),
  :deep(h3),
  :deep(h4) {
    margin: 22px 0 12px;
    font-weight: 700;
    line-height: 1.4;
    color: #0f172a;
  }

  :deep(h1) {
    padding-bottom: 10px;
    margin-top: 0;
    font-size: 22px;
    text-align: center;
    border-bottom: 2px solid rgb(99 102 241 / 25%);
  }

  :deep(h2) {
    font-size: 18px;
  }

  :deep(h3) {
    font-size: 16px;
  }

  :deep(h4) {
    font-size: 14px;
  }

  :deep(p) {
    margin: 0 0 12px;
    text-align: justify;
  }

  :deep(ul),
  :deep(ol) {
    padding-left: 22px;
    margin: 0 0 12px;
  }

  :deep(li) {
    margin: 4px 0;
  }

  :deep(table) {
    width: 100%;
    margin: 14px 0;
    overflow: hidden;
    font-size: 13px;
    border-collapse: collapse;
    border: 1px solid rgb(148 163 184 / 30%);
    border-radius: 8px;

    tr:nth-child(2n) td {
      background: #f8fafc;
    }

    td {
      padding: 8px 12px;
      color: #334155;
      border: 1px solid rgb(148 163 184 / 22%);
    }

    tr:first-child td {
      font-weight: 600;
      color: #1e293b;
      background: rgb(99 102 241 / 7%);
    }
  }
}

/* Excel 预览 */
.excel-preview {
  border-radius: 10px;

  :deep(.el-tabs__header) {
    margin-bottom: 0;
  }
}

.excel-scroll {
  max-height: 56vh;
  overflow: auto;
  border-radius: 8px;
}

.excel-table {
  min-width: 100%;
  font-size: 12.5px;
  border-collapse: separate;
  border-spacing: 0;

  td {
    padding: 7px 12px;
    color: #334155;
    white-space: nowrap;
    border-right: 1px solid rgb(148 163 184 / 18%);
    border-bottom: 1px solid rgb(148 163 184 / 18%);

    &:first-child {
      border-left: 1px solid rgb(148 163 184 / 18%);
    }
  }

  tbody tr:nth-child(2n) td {
    background: #f8fafc;
  }

  tr.is-head td {
    position: sticky;
    top: 0;
    z-index: 1;
    font-weight: 600;
    color: #1e293b;
    background: rgb(99 102 241 / 9%);
  }
}

.excel-tip {
  padding: 8px 4px 0;
  font-size: 11.5px;
  color: #94a3b8;
}

/* PPT 预览 */
.ppt-preview {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.ppt-toolbar {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12.5px;
  color: #64748b;
}

.ppt-tip {
  color: #94a3b8;
}

.ppt-stage {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.ppt-slide {
  position: relative;
  display: flex;
  flex-direction: column;
  padding: 26px 30px;
  overflow: hidden;
  background: #fff;
  border: 1px solid rgb(148 163 184 / 22%);
  border-radius: 12px;
  box-shadow: 0 3px 10px rgb(15 23 42 / 6%);

  /* 16:9 幻灯片比例 */
  aspect-ratio: 16 / 9;
}

.ppt-slide > .ppt-slide-title,
.ppt-slide > .ppt-slide-body {
  position: relative;
  z-index: 1;
}

.ppt-index {
  position: absolute;
  top: 10px;
  right: 14px;
  font-size: 11.5px;
  font-weight: 600;
  color: #cbd5e1;
}

.ppt-slide-title {
  flex: none;
  padding-bottom: 10px;
  margin: 0 0 14px;
  font-size: 17px;
  font-weight: 700;
  line-height: 1.45;
  color: #1e293b;
  border-bottom: 2px solid rgb(249 115 22 / 30%);
}

.ppt-slide-body {
  flex: 1;
  min-height: 0;
  padding-left: 18px;
  margin: 0;
  overflow: auto;
  font-size: 13.5px;
  line-height: 1.8;
  color: #334155;

  li {
    margin: 5px 0;
    word-break: break-word;
  }
}

/* 文本预览 */
.text-preview {
  padding: 18px 20px;
  margin: 0;
  overflow: auto;
  font-family: ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 12.5px;
  line-height: 1.7;
  color: #334155;
  white-space: pre-wrap;
  background: #f8fafc;
  border: 1px solid rgb(148 163 184 / 18%);
  border-radius: 10px;
}

.doc-preview-footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
}
</style>
