<template>
  <div class="plugin-page">
    <!-- 头部 -->
    <div class="glass-card hero">
      <div class="hero-top">
        <div class="hero-left">
          <div class="hero-icon">
            <el-icon :size="24"><Box /></el-icon>
          </div>
          <div>
            <h2 class="hero-title">
              插件安装
              <el-tag size="small" effect="light" round type="primary">Plugin</el-tag>
            </h2>
            <p class="page-desc">
              安装第三方插件或创建自研插件，按 Preset 启用后即可在对话中生效
            </p>
            <div class="hero-meta">
              <span class="meta-chip">{{ plugins.length }} 个插件</span>
              <span class="meta-chip">{{ enabledCount }} 个已启用</span>
              <span class="meta-chip">{{ toolCount }} 个扩展工具</span>
            </div>
          </div>
        </div>
        <div class="hero-actions">
          <el-button :icon="Upload" @click="openInstall">安装第三方插件</el-button>
          <el-button type="primary" :icon="Plus" @click="openDialog()">新建自研插件</el-button>
        </div>
      </div>

      <!-- 生效链路 -->
      <div class="flow-strip">
        <div class="flow-node">
          <span class="fn-icon"><el-icon :size="15"><Upload /></el-icon></span>
          <div class="fn-text">
            <span>安装插件</span>
            <small>上传清单 / 表单创建</small>
          </div>
        </div>
        <el-icon class="flow-arrow"><ArrowRight /></el-icon>
        <div class="flow-node accent">
          <span class="fn-icon"><el-icon :size="15"><Connection /></el-icon></span>
          <div class="fn-text">
            <span>Preset 启用</span>
            <small>按预设选择生效插件</small>
          </div>
        </div>
        <el-icon class="flow-arrow"><ArrowRight /></el-icon>
        <div class="flow-node">
          <span class="fn-icon"><el-icon :size="15"><ChatDotRound /></el-icon></span>
          <div class="fn-text">
            <span>对话生效</span>
            <small>注入指令 + 扩展工具</small>
          </div>
        </div>
      </div>
    </div>

    <!-- 页签：已安装 / 插件市场 -->
    <div class="page-tabs">
      <button class="pt-item" :class="{ active: activeTab === 'installed' }" @click="switchTab('installed')">
        已安装插件
        <span class="pt-count">{{ installedTotal }}</span>
      </button>
      <button class="pt-item" :class="{ active: activeTab === 'market' }" @click="switchTab('market')">
        插件市场
        <span class="pt-badge">最新</span>
      </button>
    </div>

    <!-- DSH 官方 Web GUI：市场插件中的客户端扩展在此渲染 -->
    <DshWebPanel />

    <!-- 插件市场：列出 dsh-market 社区目录中的最新插件 -->
    <div v-show="activeTab === 'market'" class="market-panel">
      <div class="market-toolbar">
        <el-input
          v-model="marketQuery"
          placeholder="搜索插件名称或描述…"
          :prefix-icon="Search"
          clearable
          class="market-search"
          @input="onMarketQuery"
        />
        <el-select
          v-model="marketCategory"
          placeholder="全部分类"
          clearable
          class="market-select"
          @change="loadMarket(false, 1)"
        >
          <el-option v-for="c in marketCategories" :key="c.key" :label="c.title || c.key" :value="c.key" />
        </el-select>
        <el-button :icon="Refresh" :loading="marketLoading" @click="loadMarket(true)">刷新</el-button>
        <span class="market-meta">共 {{ marketTotal }} 个插件 · 来自 dsh-market 社区目录</span>
      </div>

      <div v-loading="marketLoading" class="market-grid">
        <div v-for="p in marketItems" :key="p.name" class="glass-card market-card">
          <div class="mc-head">
            <a
              class="mc-name"
              :href="sourceUrl(p) || undefined"
              target="_blank"
              rel="noopener noreferrer"
              :title="`打开源码：${sourceUrl(p) || p.title || p.name}`"
            >
              {{ p.title || p.name }}
            </a>
            <span v-if="p.version" class="mc-version mono">v{{ p.version }}</span>
          </div>
          <div class="mc-sub mono">{{ p.name }}</div>
          <div class="mc-tags">
            <el-tag v-if="p.category_title" size="small" effect="plain" round>{{ p.category_title }}</el-tag>
            <span v-if="p.published_at" class="mc-date">{{ formatPublished(p.published_at) }}</span>
          </div>
          <p class="mc-desc">{{ p.description || '暂无描述' }}</p>
          <div class="mc-actions">
            <el-button
              size="small"
              type="primary"
              :icon="Download"
              :loading="installingName === p.name"
              :disabled="p.installed || (!!installingName && installingName !== p.name)"
              @click="installMarket(p)"
            >
              {{ p.installed ? '已安装' : '安装' }}
            </el-button>
            <el-button size="small" link type="primary" :icon="CopyDocument" @click="copyInstall(p)">
              复制命令
            </el-button>
          </div>
        </div>
        <el-empty
          v-if="!marketItems.length && !marketLoading"
          description="没有匹配的插件，换个关键词或分类试试"
        />
      </div>

      <div v-if="marketTotal > marketPageSize" class="market-pager">
        <el-pagination
          background
          layout="prev, pager, next, total"
          :total="marketTotal"
          :page-size="marketPageSize"
          :current-page="marketPage"
          @current-change="onMarketPageChange"
        />
      </div>
    </div>

    <!-- 已安装：市场插件 + 平台插件 -->
    <div v-show="activeTab === 'installed'" class="installed-panel">
      <div v-if="marketInstalled.length" class="installed-market">
        <div class="im-head">
          <span class="im-title">来自插件市场</span>
          <span class="im-sub">共 {{ marketInstalled.length }} 个 · 已按有效性排序，无效插件沉底</span>
          <el-button
            size="small"
            :icon="Refresh"
            :loading="syncing"
            class="im-sync"
            title="让平台聊天 profile 与已装插件保持一致：聊天型补进、残留移除（幂等）"
            @click="syncPlatform"
          >
            同步平台插件
          </el-button>
        </div>

        <div class="eff-bar">
          <button
            v-for="option in effFilters"
            :key="option.value"
            class="eff-chip"
            :class="[option.value, { on: effFilter === option.value }]"
            @click="effFilter = option.value"
          >
            <span class="eff-dot"></span>
            {{ option.label }}
            <span class="eff-count">{{ option.count }}</span>
          </button>
        </div>

        <div class="market-grid">
          <div v-for="p in filteredInstalled" :key="p.name" class="glass-card market-card">
            <div class="mc-head">
              <a
                class="mc-name"
                :href="sourceUrl(p) || undefined"
                target="_blank"
                rel="noopener noreferrer"
                :title="`打开源码：${sourceUrl(p) || p.title || p.name}`"
              >
                {{ p.title || p.name }}
              </a>
              <span v-if="versionBadge(p)" class="mc-version mono">{{ versionBadge(p) }}</span>
            </div>
            <div v-if="p.title !== p.name" class="mc-sub mono">{{ p.name }}</div>
            <div class="mc-tags">
              <el-tag v-if="p.category_title" size="small" effect="plain" round>{{ p.category_title }}</el-tag>
              <el-tag size="small" effect="plain" type="success" round>市场插件</el-tag>
              <el-tag
                v-if="p.local_source"
                size="small"
                effect="plain"
                type="info"
                round
                :title="localPath(p)"
              >
                本地源码
              </el-tag>
              <el-tag
                v-if="p.is_bundle"
                size="small"
                effect="plain"
                :type="p.bundle_enabled ? 'success' : 'warning'"
                round
              >
                {{ p.bundle_enabled ? '组合包已启用' : '组合包未启用' }}
              </el-tag>
            </div>
            <div class="eff-badge" :class="effOf(p).level" :title="effOf(p).reason">
              <el-icon :size="13">
                <CircleCheck v-if="effOf(p).level === 'ready'" />
                <Refresh v-else-if="effOf(p).level === 'sdk'" />
                <Monitor v-else-if="effOf(p).level === 'gui'" />
                <Warning v-else />
              </el-icon>
              <span class="eff-label">{{ effOf(p).label }}</span>
            </div>
            <p class="eff-reason">{{ effOf(p).reason }}</p>
            <p class="mc-desc">{{ p.description || '暂无描述' }}</p>
            <div class="mc-actions">
              <el-button
                size="small"
                link
                type="danger"
                :icon="Delete"
                :loading="uninstallingName === p.name"
                :disabled="!!uninstallingName && uninstallingName !== p.name"
                @click="uninstallMarket(p)"
              >
                卸载
              </el-button>
            </div>
          </div>
        </div>
      </div>

      <!-- 平台插件：上传清单 / 自研创建 -->
      <div v-if="plugins.length" class="origin-bar">
        <button
          v-for="opt in originOptions"
          :key="opt.value"
          class="origin-chip"
          :class="[opt.value, { on: originFilter === opt.value }]"
          @click="originFilter = opt.value"
        >
          <span class="origin-dot"></span>
          {{ opt.label }}
          <span class="origin-count">{{ originCounts[opt.value] }}</span>
        </button>
        <span class="origin-tip">平台内置插件由系统维护，可停用或从 Preset 排除</span>
      </div>

      <div v-loading="loading" class="plugin-grid">
      <div v-for="p in filteredPlugins" :key="p.id" class="glass-card plugin-card" :class="{ disabled: !p.enabled }">
        <div class="pc-head">
          <div class="pc-title-wrap">
            <span class="pc-icon" :class="p.kind">
              <el-icon :size="17">
                <MagicStick v-if="p.kind === 'prompt'" />
                <Link v-else />
              </el-icon>
            </span>
            <div class="pc-title">
              <div class="pc-name">
                {{ p.name }}
                <span class="pc-version mono">v{{ p.version }}</span>
              </div>
              <div class="pc-sub mono">{{ p.key }}</div>
            </div>
          </div>
          <el-switch v-model="p.enabled" size="small" @change="handleToggle(p)" />
        </div>

        <div class="pc-tags">
          <el-tag size="small" effect="plain" :type="p.kind === 'prompt' ? 'primary' : 'success'" round>
            {{ p.kind === 'prompt' ? '指令插件' : '工具插件' }}
          </el-tag>
          <el-tag size="small" effect="plain" :type="originTagType(p)" round>
            {{ originLabel(p) }}
          </el-tag>
          <span v-if="p.author" class="pc-author">{{ p.author }}</span>
        </div>

        <p class="pc-desc">{{ p.description || '暂无描述' }}</p>

        <div v-if="p.kind === 'prompt'" class="pc-prompt">{{ p.system_prompt || '（未设置指令内容）' }}</div>
        <div v-else class="pc-tools">
          <span v-for="t in p.tools" :key="t.name" class="tool-chip">
            <el-icon :size="12"><Link /></el-icon>{{ t.name }}
          </span>
          <span v-if="!p.tools.length" class="pc-empty-tip">未声明工具</span>
        </div>

        <div class="pc-actions">
          <el-button size="small" link type="primary" :icon="View" @click="openDetail(p)">详情与自测</el-button>
          <el-button v-if="p.source !== 'builtin'" size="small" link type="primary" :icon="Edit" @click="openDialog(p)">编辑</el-button>
          <el-button v-if="p.source !== 'builtin'" size="small" link type="danger" :icon="Delete" @click="handleDelete(p)">删除</el-button>
          <span v-else class="pc-builtin-tip">系统内置，不可编辑/删除</span>
        </div>
      </div>

      <el-empty
        v-if="!filteredPlugins.length && !loading"
        :description="originFilter === 'all' ? '暂无插件，安装第三方插件或创建自研插件' : '该来源下暂无插件'"
      />
      </div>
    </div>

    <!-- 安装第三方插件 -->
    <el-dialog v-model="installVisible" title="安装第三方插件" width="560px" class="plugin-dialog">
      <el-upload
        drag
        :auto-upload="false"
        :show-file-list="false"
        accept=".json,.zip"
        :on-change="onFileChange"
        class="upload-area"
      >
        <el-icon class="upload-icon"><UploadFilled /></el-icon>
        <div class="upload-text">将 .json 清单或 .zip 安装包拖到此处，或<em>点击选择</em></div>
        <div class="upload-tip">zip 包内需包含 plugin.json / manifest.json</div>
      </el-upload>

      <div v-if="pickedFile" class="picked-file">
        <el-icon><Document /></el-icon>
        <span class="mono">{{ pickedFile.name }}</span>
        <span class="fsize">{{ formatSize(pickedFile.size) }}</span>
      </div>

      <el-divider content-position="left"><span class="divider-text">或快速体验</span></el-divider>
      <div class="sample-row">
        <el-button
          v-for="s in samples"
          :key="s.key"
          size="small"
          plain
          :icon="MagicStick"
          @click="installSample(s)"
        >
          安装示例：{{ s.name }}
        </el-button>
      </div>

      <template #footer>
        <el-button @click="installVisible = false">取消</el-button>
        <el-button type="primary" :loading="installing" :disabled="!pickedFile" @click="handleInstall">
          安装
        </el-button>
      </template>
    </el-dialog>

    <!-- 新建 / 编辑自研插件 -->
    <el-dialog
      v-model="dialogVisible"
      :title="editingId ? '编辑插件' : '新建自研插件'"
      width="720px"
      class="plugin-dialog"
    >
      <el-form :model="form" label-width="92px">
        <div class="form-row">
          <el-form-item label="插件标识" required>
            <el-input v-model="form.key" placeholder="仅字母数字下划线，如 my-plugin" :disabled="!!editingId" />
          </el-form-item>
          <el-form-item label="插件名称" required>
            <el-input v-model="form.name" placeholder="如 日志分析助手" />
          </el-form-item>
        </div>
        <div class="form-row">
          <el-form-item label="版本">
            <el-input v-model="form.version" placeholder="1.0.0" />
          </el-form-item>
          <el-form-item label="作者">
            <el-input v-model="form.author" placeholder="作者 / 团队" />
          </el-form-item>
        </div>
        <div class="form-row">
          <el-form-item label="类型">
            <el-radio-group v-model="form.kind">
              <el-radio-button label="prompt">指令插件</el-radio-button>
              <el-radio-button label="tool">工具插件</el-radio-button>
            </el-radio-group>
          </el-form-item>
          <el-form-item label="来源">
            <el-select v-model="form.source" style="width: 100%">
              <el-option label="自研 (local)" value="local" />
              <el-option label="第三方 (upload)" value="upload" />
              <el-option
                v-if="form.source === 'cordis-market'"
                label="插件市场 (cordis-market)"
                value="cordis-market"
                disabled
              />
            </el-select>
          </el-form-item>
        </div>
        <el-form-item label="描述">
          <el-input v-model="form.description" placeholder="简要说明插件能力与适用场景" />
        </el-form-item>
        <el-form-item label="指令内容">
          <el-input
            v-model="form.system_prompt"
            type="textarea"
            :rows="6"
            placeholder="例如：分析日志时先按时间排序，输出 Markdown 表格……"
          />
          <div class="form-tip">该内容会追加到所选 Preset 的系统提示词中</div>
        </el-form-item>
        <el-form-item v-if="form.kind === 'tool'" label="工具声明">
          <el-input v-model="toolsJson" type="textarea" :rows="9" class="mono-input" />
          <div class="form-tip">
            JSON 数组，每项含 name / description / parameters / request（method、url、params、body，字符串中可用
            <code>{参数名}</code> 占位）
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="handleSave">保存</el-button>
      </template>
    </el-dialog>

    <!-- 详情 / 自测 -->
    <el-drawer v-model="detailVisible" :title="detail?.name ?? '插件详情'" size="520px">
      <div v-if="detail" class="detail-body">
        <div class="detail-meta">
          <el-tag size="small" effect="plain" :type="detail.kind === 'prompt' ? 'primary' : 'success'" round>
            {{ detail.kind === 'prompt' ? '指令插件' : '工具插件' }}
          </el-tag>
          <el-tag size="small" effect="plain" :type="originTagType(detail)" round>
            {{ originLabel(detail) }}
          </el-tag>
          <span class="mono detail-key">{{ detail.key }} v{{ detail.version }}</span>
        </div>
        <p class="detail-desc">{{ detail.description || '暂无描述' }}</p>

        <h4 class="detail-title">注入的指令</h4>
        <pre class="code-block">{{ detail.system_prompt || '（未设置）' }}</pre>

        <template v-if="detail.tools.length">
          <h4 class="detail-title">声明的工具</h4>
          <div v-for="t in detail.tools" :key="t.name" class="detail-tool">
            <div class="dt-head">
              <span class="mono dt-name">plugin__{{ detail.key }}__{{ t.name }}</span>
              <el-button size="small" link type="primary" :loading="testingTool === t.name" @click="runToolTest(t)">
                调用
              </el-button>
            </div>
            <div class="dt-desc">{{ t.description || '（无描述）' }}</div>
            <div class="dt-request mono">
              {{
                t.capability
                  ? `内置能力：${t.capability}`
                  : `${(t.request.method || 'GET').toUpperCase()} ${t.request.url || '（缺少 url）'}`
              }}
            </div>
            <pre v-if="toolResults[t.name]" class="code-block result-block" :class="{ error: toolErrors[t.name] }">{{
              toolResults[t.name]
            }}</pre>
          </div>
        </template>

        <h4 class="detail-title">注入内容预览（含插件标识头）</h4>
        <el-button size="small" :icon="Refresh" :loading="testingPrompt" @click="runPromptTest">重新生成预览</el-button>
        <pre class="code-block preview-block">{{ promptPreview || '点击上方按钮生成预览' }}</pre>
      </div>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  ArrowRight,
  Box,
  ChatDotRound,
  CircleCheck,
  Connection,
  CopyDocument,
  Delete,
  Document,
  Download,
  Edit,
  Link,
  MagicStick,
  Monitor,
  Plus,
  Refresh,
  Search,
  TopRight,
  Upload,
  UploadFilled,
  View,
  Warning
} from '@element-plus/icons-vue'
import {
  createPlugin,
  deletePlugin,
  fetchInstalledMarketPlugins,
  fetchPluginMarket,
  installMarketPlugin,
  installPlugin,
  listPluginSamples,
  listPlugins,
  syncPlatformProfile,
  testPlugin,
  togglePlugin,
  uninstallMarketPlugin,
  updatePlugin
} from '@/api/plugins'
import type { MarketEffectiveness, MarketPlugin, Plugin, PluginTool } from '@/types'
import DshWebPanel from './DshWebPanel.vue'

const plugins = ref<Plugin[]>([])
const samples = ref<Partial<Plugin>[]>([])
const loading = ref(false)
const saving = ref(false)
const installing = ref(false)

const installVisible = ref(false)
const pickedFile = ref<File | null>(null)

const dialogVisible = ref(false)
const editingId = ref<string | null>(null)
const toolsJson = ref('[]')

const detailVisible = ref(false)
const detail = ref<Plugin | null>(null)
const promptPreview = ref('')
const testingPrompt = ref(false)
const testingTool = ref('')
const toolResults = reactive<Record<string, string>>({})
const toolErrors = reactive<Record<string, boolean>>({})

const form = reactive({
  key: '',
  name: '',
  version: '1.0.0',
  author: '',
  description: '',
  kind: 'prompt' as Plugin['kind'],
  system_prompt: '',
  source: 'local' as Plugin['source'],
  enabled: true
})

const enabledCount = computed(() => plugins.value.filter((p) => p.enabled).length)
const toolCount = computed(() => plugins.value.reduce((n, p) => n + (p.tools?.length ?? 0), 0))

// ---------------------------------------------------------------- 已安装插件来源分类
// 只看两类：平台内置 / 自研·第三方（市场安装的同属第三方）
type OriginFilter = 'all' | 'builtin' | 'local'
const originFilter = ref<OriginFilter>('all')
const originOptions: { value: OriginFilter; label: string }[] = [
  { value: 'all', label: '全部' },
  { value: 'builtin', label: '平台内置' },
  { value: 'local', label: '自研/第三方' }
]
const originCounts = computed(() => {
  const builtin = plugins.value.filter((p) => p.origin === 'builtin').length
  return { all: plugins.value.length, builtin, local: plugins.value.length - builtin }
})
const filteredPlugins = computed(() => {
  if (originFilter.value === 'all') return plugins.value
  return originFilter.value === 'builtin'
    ? plugins.value.filter((p) => p.origin === 'builtin')
    : plugins.value.filter((p) => p.origin !== 'builtin')
})
function originLabel(p: Pick<Plugin, 'origin' | 'source'>): string {
  if (p.origin === 'builtin') return '平台内置'
  if (p.origin === 'market') return '插件市场'
  return p.source === 'upload' ? '第三方' : '自研'
}
function originTagType(p: Pick<Plugin, 'origin'>): 'primary' | 'warning' | 'info' {
  if (p.origin === 'builtin') return 'primary'
  if (p.origin === 'market') return 'warning'
  return 'info'
}
// ---------------------------------------------------------------- 插件市场
const activeTab = ref<'installed' | 'market'>('installed')
const marketItems = ref<MarketPlugin[]>([])
const marketCategories = ref<{ key: string; title: string }[]>([])
const marketTotal = ref(0)
const marketLoading = ref(false)
const marketQuery = ref('')
const marketCategory = ref('')
const marketPage = ref(1)
const marketPageSize = 24
const marketLoaded = ref(false)
const installingName = ref('')
const uninstallingName = ref('')
const syncing = ref(false)
const marketInstalled = ref<MarketPlugin[]>([])
const installedTotal = computed(() => plugins.value.length + marketInstalled.value.length)
let marketTimer: number | undefined

function switchTab(tab: 'installed' | 'market') {
  activeTab.value = tab
  if (tab === 'market' && !marketLoaded.value) loadMarket()
}

/** 读取已安装的市场插件（dsh web profile） */
async function loadInstalledMarket() {
  try {
    marketInstalled.value = (await fetchInstalledMarketPlugins()).data.items
  } catch {
    marketInstalled.value = []
  }
}

/** 有效性判定：优先用后端 effectiveness，缺失时按旧规则降级推断 */
function effOf(p: MarketPlugin): MarketEffectiveness {
  if (p.effectiveness) return p.effectiveness
  if (p.chat_capable && p.platform_enabled) {
    return { level: 'sdk', label: '需切换 SDK 模式', reason: '聊天能力已同步，但需 SDK 运行时加载' }
  }
  if (p.chat_capable) {
    return { level: 'sdk', label: '需切换 SDK 模式', reason: '具备聊天能力，尚未同步到平台 profile' }
  }
  return { level: 'gui', label: '仅官方 GUI', reason: '仅提供官方 Web GUI 客户端扩展' }
}

/** 有效性筛选：all + 四档 */
const effFilter = ref<'all' | MarketEffectiveness['level']>('all')
const filteredInstalled = computed(() =>
  effFilter.value === 'all'
    ? marketInstalled.value
    : marketInstalled.value.filter((p) => effOf(p).level === effFilter.value)
)

const effFilters = computed(() => {
  const counts: Record<string, number> = { ready: 0, sdk: 0, gui: 0, duplicate: 0 }
  for (const p of marketInstalled.value) counts[effOf(p).level] += 1
  return [
    { value: 'all', label: '全部', count: marketInstalled.value.length },
    { value: 'ready', label: '本平台可用', count: counts.ready },
    { value: 'sdk', label: '需切换 SDK', count: counts.sdk },
    { value: 'gui', label: '仅官方 GUI', count: counts.gui },
    { value: 'duplicate', label: '功能重复', count: counts.duplicate }
  ] as const
})

/** 手动同步平台聊天 profile（幂等）：聊天型插件补进 weftrix、残留依赖移除 */
async function syncPlatform() {
  if (syncing.value) return
  syncing.value = true
  try {
    const res = await syncPlatformProfile()
    const d = res.data
    if (d.ok) {
      if (!d.added.length && !d.removed.length) {
        ElMessage.success('平台聊天插件已是最新，无需同步')
      } else {
        const parts: string[] = []
        if (d.added.length) parts.push(`新启用 ${d.added.length} 个（${d.added.join('、')}）`)
        if (d.removed.length) parts.push(`移除 ${d.removed.length} 个（${d.removed.join('、')}）`)
        ElMessage.success(`同步完成：${parts.join('，')}`)
      }
    } else {
      ElMessage.warning(
        `同步完成但有 ${d.errors.length} 项失败：${d.errors.map((e) => `${e.name}（${e.error}）`).join('、')}`
      )
    }
    await loadInstalledMarket()
  } catch {
    // 请求异常由 axios 拦截器统一提示
  } finally {
    syncing.value = false
  }
}

async function loadMarket(refresh = false, page = marketPage.value) {
  marketLoading.value = true
  try {
    const res = await fetchPluginMarket({
      page,
      page_size: marketPageSize,
      q: marketQuery.value.trim(),
      category: marketCategory.value,
      refresh
    })
    marketItems.value = res.data.items
    marketCategories.value = res.data.categories
    marketTotal.value = res.data.total
    marketPage.value = res.data.page
    marketLoaded.value = true
  } finally {
    marketLoading.value = false
  }
}

function onMarketPageChange(page: number) {
  marketPage.value = page
  loadMarket()
  document.querySelector('.market-panel')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

function onMarketQuery() {
  window.clearTimeout(marketTimer)
  marketTimer = window.setTimeout(() => loadMarket(false, 1), 350)
}

/** 插件源码地址：仓库地址优先，其次由 owner/repo 形式的标题推导 GitHub 地址 */
function sourceUrl(p: MarketPlugin): string {
  if (p.repository) return p.repository.replace(/\.git$/, '')
  const title = (p.title || '').trim()
  if (/^[\w.-]+\/[\w.-]+$/.test(title)) return `https://github.com/${title}`
  return p.homepage || ''
}

/** 版本徽标：只展示合法版本号，避免把 link:/file: 安装 spec 当成版本 */
function versionBadge(p: MarketPlugin): string {
  const value = (p.version || p.installed_version || '').trim()
  return /^\d/.test(value) ? `v${value}` : ''
}

/** 本地源码安装路径（去掉 link:/file:/workspace: 前缀） */
function localPath(p: MarketPlugin): string {
  return (p.installed_spec || '').replace(/^(v?link|file|workspace):/, '')
}

function formatPublished(iso: string): string {
  const ts = new Date(iso).getTime()
  if (!ts) return ''
  const days = Math.floor((Date.now() - ts) / 86400000)
  if (days <= 0) return '今天更新'
  if (days === 1) return '昨天更新'
  if (days < 30) return `${days} 天前更新`
  const d = new Date(iso)
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

function openMarket(p: MarketPlugin) {
  const url = p.homepage || p.repository
  if (url) window.open(url, '_blank')
}

async function copyInstall(p: MarketPlugin) {
  const cmd = `dsh plugin --profile web add ${p.name}`
  try {
    await navigator.clipboard.writeText(cmd)
    ElMessage.success('安装命令已复制')
  } catch {
    ElMessage.info(cmd)
  }
}

/** 安装市场插件：后端调用 dsh CLI 写入 web profile；版本不兼容时可切换兼容模式 */
async function installMarket(p: MarketPlugin) {
  if (p.installed || installingName.value) return
  installingName.value = p.name
  try {
    let res = await installMarketPlugin(p.name)
    // dsh 版本兼容检查拦截：列出需豁免的包，用户确认后以兼容模式重试
    if (!res.data.ok && res.data.needs_exemption) {
      const pkgs = (res.data.exemptions || []).map((x) => x.package)
      const preview = pkgs.slice(0, 5).join('、') + (pkgs.length > 5 ? ` 等 ${pkgs.length} 项` : '')
      try {
        await ElMessageBox.confirm(
          `当前 dsh 运行时与「${p.title || p.name}」要求的版本不一致（需豁免：${preview}）。` +
            '兼容模式会执行 allow-version --accept-risk，可能存在运行风险，是否继续安装？',
          '版本兼容提示',
          { type: 'warning', confirmButtonText: '兼容模式安装', cancelButtonText: '取消' }
        )
      } catch {
        ElMessage.info('已取消安装')
        return
      }
      res = await installMarketPlugin(p.name, { allowIncompatible: true })
    }
    if (res.data.ok) {
      p.installed = true
      p.installed_version = res.data.version ?? ''
      const granted = (res.data.exemptions_granted || []).filter((x) => x.ok).length
      const gui = res.data.gui_restart
      const sync = res.data.platform_sync
      ElMessage.success(
        (granted
          ? `已安装：${p.title || p.name}（兼容模式，已授予 ${granted} 项版本豁免）`
          : `已安装：${p.title || p.name}`) + (gui?.restarted ? '，已自动重启 Web GUI 生效' : '')
      )
      if (sync?.synced) {
        // 聊天型插件：已自动启用进平台聊天 profile，平台对话直接可用
        ElMessageBox.alert(
          `<div style="line-height:1.75;font-size:13px;color:#334155">
            <p style="margin:0 0 8px">「${p.title || p.name}」注册了聊天工具/子 Agent，属于<b>聊天型插件</b>。</p>
            <p style="margin:0 0 8px">已自动启用进平台聊天 profile，<b>在当前平台对话中即可使用</b>；同时也在官方 Web GUI 中可用。</p>
            <p style="margin:0;color:#64748b;font-size:12px">提示：平台对话需运行在 SDK 模式，插件能力会在下一轮对话自动加载。</p>
          </div>`,
          '插件已在平台对话生效',
          {
            type: 'success',
            dangerouslyUseHTMLString: true,
            confirmButtonText: '我知道了',
            customClass: 'market-plugin-hint',
            showCancelButton: false
          }
        ).catch(() => {})
      } else {
        // 纯 Web UI 插件：只在 DSH 官方 Web GUI 客户端中渲染生效
        ElMessageBox.alert(
          `<div style="line-height:1.75;font-size:13px;color:#334155">
            <div style="display:flex;align-items:center;gap:10px;margin-bottom:12px">
              <div style="width:34px;height:34px;border-radius:9px;background:rgb(91 76 240 / 12%);display:flex;align-items:center;justify-content:center;flex-shrink:0">
                <svg width="18" height="18" viewBox="0 0 1024 1024" fill="#5b4cf0"><path d="M512 64a448 448 0 1 0 0 896 448 448 0 0 0 0-896zm0 64a384 384 0 1 1 0 768 384 384 0 0 1 0-768zm-32 192v64h64v-64h-64zm0 128v320h64V448h-64z"/></svg>
              </div>
              <div>
                <div style="font-weight:600;color:#0f172a;font-size:13.5px">插件已安装，仅在官方 Web GUI 生效</div>
              </div>
            </div>
            <p style="margin:0 0 8px">该插件（主题 / 界面扩展类）通过 <code style="padding:1px 6px;background:#f1f5f9;border-radius:4px;font-size:11.5px;color:#0f172a">dsh --profile web</code> 安装，属于 <b>DSH 官方 Web GUI 客户端扩展</b>，未注册聊天工具。</p>
            <p style="margin:0 0 8px">在当前 Weftrix 平台对话界面里 <b>看不到效果</b>，请打开 DSH 官方 Web GUI 客户端体验。</p>
            <p style="margin:0;color:#64748b;font-size:12px">想要在对话中直接用自定义工具？→ 已安装插件 → 新建自研插件（Tool）→ 挂到 Preset 即可。</p>
          </div>`,
          '生效范围说明',
          {
            type: 'info',
            dangerouslyUseHTMLString: true,
            confirmButtonText: '我知道了',
            customClass: 'market-plugin-hint',
            showCancelButton: false
          }
        ).catch(() => {})
        if (sync?.error) {
          ElMessage.warning(`平台聊天同步失败：${sync.error}，可稍后在已安装列表点击「同步平台插件」重试`)
        }
      }
      if (gui?.needed && !gui.restarted) {
        ElMessage.warning(gui.error || 'DSH Web GUI 自动重启失败，请手动重启后插件才会生效')
      }
      await loadInstalledMarket()
    } else {
      ElMessage.error(`安装失败：${res.data.error || '未知错误'}`)
    }
  } catch {
    // 请求异常由 axios 拦截器统一提示
  } finally {
    installingName.value = ''
  }
}

/** 卸载市场插件：后端从 dsh web profile 移除 */
async function uninstallMarket(p: MarketPlugin) {
  if (uninstallingName.value) return
  try {
    await ElMessageBox.confirm(
      `确定卸载市场插件「${p.title || p.name}」？卸载后需重新安装才能再次使用。`,
      '卸载插件',
      { type: 'warning', confirmButtonText: '卸载', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  uninstallingName.value = p.name
  try {
    const res = await uninstallMarketPlugin(p.name)
    if (res.data.ok) {
      const gui = res.data.gui_restart
      const sync = res.data.platform_sync
      ElMessage.success(
        `已卸载：${p.title || p.name}` +
          (sync?.synced ? '，平台聊天中的启用也已移除' : '') +
          (gui?.restarted ? '，已自动重启 Web GUI 生效' : '')
      )
      if (sync?.error) {
        ElMessage.warning(`平台聊天 profile 移除失败：${sync.error}，可点击「同步平台插件」修复`)
      }
      if (gui?.needed && !gui.restarted) {
        ElMessage.warning(gui.error || 'DSH Web GUI 自动重启失败，请手动重启后插件才会移除')
      }
      marketItems.value.forEach((item) => {
        if (item.name === p.name) item.installed = false
      })
      await loadInstalledMarket()
    } else {
      ElMessage.error(`卸载失败：${res.data.error || '未知错误'}`)
    }
  } catch {
    // 请求异常由 axios 拦截器统一提示
  } finally {
    uninstallingName.value = ''
  }
}

async function loadPlugins() {
  loading.value = true
  try {
    plugins.value = (await listPlugins()).data
  } finally {
    loading.value = false
  }
}

function openInstall() {
  pickedFile.value = null
  installVisible.value = true
}

function onFileChange(file: any) {
  pickedFile.value = file.raw as File
}

function formatSize(size: number): string {
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / 1024 / 1024).toFixed(1)} MB`
}

async function handleInstall() {
  if (!pickedFile.value) {
    ElMessage.warning('请先选择安装包')
    return
  }
  installing.value = true
  try {
    const res = await installPlugin(pickedFile.value)
    ElMessage.success(`已安装插件：${res.data.name}`)
    installVisible.value = false
    await loadPlugins()
  } finally {
    installing.value = false
  }
}

async function installSample(sample: Partial<Plugin>) {
  installing.value = true
  try {
    await createPlugin({ ...sample, source: 'upload' })
    ElMessage.success(`已安装示例：${sample.name}`)
    installVisible.value = false
    await loadPlugins()
  } finally {
    installing.value = false
  }
}

function openDialog(row?: Plugin) {
  editingId.value = row?.id ?? null
  Object.assign(form, {
    key: row?.key ?? '',
    name: row?.name ?? '',
    version: row?.version ?? '1.0.0',
    author: row?.author ?? '',
    description: row?.description ?? '',
    kind: row?.kind ?? 'prompt',
    system_prompt: row?.system_prompt ?? '',
    source: row?.source ?? 'local',
    enabled: row?.enabled ?? true
  })
  toolsJson.value = JSON.stringify(row?.tools ?? [], null, 2)
  dialogVisible.value = true
}

async function handleSave() {
  if (!form.key.trim() || !form.name.trim()) {
    ElMessage.warning('插件标识与名称不能为空')
    return
  }
  let tools: PluginTool[] = []
  if (form.kind === 'tool') {
    try {
      tools = JSON.parse(toolsJson.value || '[]')
      if (!Array.isArray(tools)) throw new Error('必须是数组')
    } catch (err) {
      ElMessage.error(`工具声明 JSON 解析失败：${(err as Error).message}`)
      return
    }
  }
  saving.value = true
  try {
    const payload = { ...form, tools }
    if (editingId.value) {
      await updatePlugin(editingId.value, payload)
    } else {
      await createPlugin(payload)
    }
    ElMessage.success('保存成功')
    dialogVisible.value = false
    await loadPlugins()
  } finally {
    saving.value = false
  }
}

async function handleToggle(p: Plugin) {
  try {
    const res = await togglePlugin(p.id)
    p.enabled = res.data.enabled
    ElMessage.success(p.enabled ? '插件已启用' : '插件已停用')
  } catch {
    p.enabled = !p.enabled
  }
}

async function handleDelete(p: Plugin) {
  try {
    await ElMessageBox.confirm(`确定删除插件「${p.name}」？删除后不可恢复。`, '删除插件', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消'
    })
  } catch {
    return
  }
  await deletePlugin(p.id)
  ElMessage.success('已删除')
  await loadPlugins()
}

function openDetail(p: Plugin) {
  detail.value = p
  promptPreview.value = ''
  Object.keys(toolResults).forEach((k) => delete toolResults[k])
  Object.keys(toolErrors).forEach((k) => delete toolErrors[k])
  detailVisible.value = true
  runPromptTest()
}

async function runPromptTest() {
  if (!detail.value) return
  testingPrompt.value = true
  try {
    const res = await testPlugin(detail.value.id, {})
    promptPreview.value = res.data.prompt_preview || '（该插件没有指令内容）'
  } finally {
    testingPrompt.value = false
  }
}

async function runToolTest(tool: PluginTool) {
  if (!detail.value) return
  testingTool.value = tool.name
  try {
    const res = await testPlugin(detail.value.id, { tool: tool.name, arguments: {} })
    toolErrors[tool.name] = !res.data.ok
    toolResults[tool.name] = res.data.ok
      ? `HTTP 调用成功（${res.data.latency_ms}ms）\n${res.data.result}`
      : `调用失败：${res.data.error}`
    if (res.data.ok) ElMessage.success('工具调用成功')
  } finally {
    testingTool.value = ''
  }
}

onMounted(async () => {
  await Promise.all([loadPlugins(), loadInstalledMarket()])
  try {
    samples.value = (await listPluginSamples()).data
  } catch {
    samples.value = []
  }
})
</script>

<style scoped lang="scss">
.plugin-page {
  position: relative;
  height: 100%;
  padding: 20px;
  overflow-y: auto;
  overflow-x: hidden;
  background: linear-gradient(135deg, #f8fafc 0%, #f0f9ff 50%, #faf5ff 100%);
  display: flex;
  flex-direction: column;
  gap: 16px;

  &::before,
  &::after {
    position: absolute;
    content: '';
    border-radius: 50%;
    pointer-events: none;
  }

  &::before {
    top: -120px;
    left: 6%;
    width: 420px;
    height: 420px;
    background: radial-gradient(circle, rgb(56 189 248 / 12%), transparent 65%);
  }

  &::after {
    right: 2%;
    bottom: -160px;
    width: 480px;
    height: 480px;
    background: radial-gradient(circle, rgb(124 92 252 / 12%), transparent 65%);
  }
}

.glass-card {
  position: relative;
  z-index: 1;
  flex-shrink: 0;
  background: rgb(255 255 255 / 88%);
  backdrop-filter: blur(12px);
  border: 1px solid rgb(148 163 184 / 15%);
  border-radius: 16px;
  box-shadow: 0 4px 24px rgb(15 23 42 / 5%);
  padding: 20px 24px;
}

.hero {
  overflow: hidden;

  &::before {
    position: absolute;
    top: -70px;
    right: -50px;
    width: 280px;
    height: 280px;
    content: '';
    background: radial-gradient(circle, rgb(99 102 241 / 14%), transparent 65%);
    pointer-events: none;
  }

  .hero-top {
    position: relative;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    flex-wrap: wrap;
  }

  .hero-left {
    display: flex;
    align-items: center;
    gap: 14px;
  }

  .hero-icon {
    width: 46px;
    height: 46px;
    border-radius: 13px;
    background: linear-gradient(135deg, #0ea5e9 0%, #6366f1 100%);
    display: flex;
    align-items: center;
    justify-content: center;
    color: #fff;
    box-shadow: 0 6px 16px rgb(99 102 241 / 30%);
    flex-shrink: 0;
  }

  .hero-title {
    margin: 0;
    font-size: 18px;
    font-weight: 600;
    color: #1e293b;
    display: flex;
    align-items: center;
    gap: 10px;
  }

  .page-desc {
    margin: 4px 0 0;
    font-size: 12px;
    color: #64748b;
  }

  .hero-meta {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin-top: 9px;
  }

  .meta-chip {
    padding: 2px 10px;
    font-size: 11px;
    color: #475569;
    background: rgb(148 163 184 / 10%);
    border: 1px solid rgb(148 163 184 / 18%);
    border-radius: 999px;
  }

  .hero-actions {
    display: flex;
    gap: 10px;
  }
}

.flow-strip {
  position: relative;
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 18px;
  padding: 12px 14px;
  background: linear-gradient(135deg, rgb(93 135 255 / 5%), rgb(124 92 252 / 5%));
  border: 1px solid rgb(93 135 255 / 14%);
  border-radius: 12px;

  .flow-node {
    flex: 1;
    display: flex;
    align-items: center;
    gap: 10px;
    min-width: 0;
    padding: 9px 12px;
    background: rgb(255 255 255 / 85%);
    border: 1px solid rgb(148 163 184 / 16%);
    border-radius: 10px;
    box-shadow: 0 2px 8px rgb(15 23 42 / 3%);
    transition: all 0.2s;

    &:hover {
      border-color: rgb(93 135 255 / 40%);
      box-shadow: 0 4px 12px rgb(93 135 255 / 12%);
    }

    &.accent .fn-icon {
      background: linear-gradient(135deg, #7c5cfc 0%, #5d87ff 100%);
    }
  }

  .fn-icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 30px;
    height: 30px;
    color: #fff;
    background: linear-gradient(135deg, #38bdf8 0%, #6366f1 100%);
    border-radius: 8px;
    flex-shrink: 0;
  }

  .fn-text {
    display: flex;
    flex-direction: column;
    min-width: 0;

    span {
      font-size: 12.5px;
      font-weight: 600;
      color: #1e293b;
      white-space: nowrap;
    }

    small {
      font-size: 11px;
      color: #94a3b8;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
  }

  .flow-arrow {
    color: #94a3b8;
    flex-shrink: 0;
  }

  @media (max-width: 900px) {
    flex-direction: column;
    align-items: stretch;

    .flow-arrow {
      align-self: center;
      transform: rotate(90deg);
    }
  }
}

/* ---------- 页签：已安装 / 插件市场 ---------- */
.page-tabs {
  position: relative;
  z-index: 1;
  display: inline-flex;
  align-self: flex-start;
  padding: 4px;
  background: rgb(255 255 255 / 80%);
  border: 1px solid rgb(226 234 245 / 90%);
  border-radius: 12px;
  box-shadow: var(--app-shadow-sm);

  .pt-item {
    display: inline-flex;
    gap: 7px;
    align-items: center;
    padding: 8px 18px;
    font-size: 13px;
    font-weight: 500;
    color: var(--app-text-3);
    cursor: pointer;
    background: transparent;
    border: none;
    border-radius: 9px;
    transition: all 0.18s;

    &:hover {
      color: var(--app-primary);
    }

    &.active {
      color: var(--app-primary);
      background: var(--app-primary-soft);
      box-shadow: inset 0 0 0 1px rgb(93 135 255 / 22%);
    }
  }

  .pt-count {
    padding: 0 7px;
    font-size: 11px;
    line-height: 17px;
    color: var(--app-text-3);
    background: rgb(148 163 184 / 14%);
    border-radius: 999px;
  }

  .pt-badge {
    padding: 0 6px;
    font-size: 10px;
    line-height: 16px;
    color: #ea580c;
    background: #ffedd5;
    border-radius: 999px;
  }
}

/* ---------- 插件市场 ---------- */
.market-panel {
  position: relative;
  z-index: 1;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.market-toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;

  .market-search {
    width: 280px;
  }

  .market-select {
    width: 180px;
  }
}

.market-meta {
  margin-left: auto;
  font-size: 12px;
  color: var(--app-text-3);
}

.market-pager {
  display: flex;
  justify-content: flex-end;
  padding: 4px 2px 8px;
}

.market-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
  gap: 16px;
  min-height: 200px;
}

.market-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 18px 20px;
  transition: all 0.2s;

  &:hover {
    border-color: rgb(93 135 255 / 45%);
    box-shadow: 0 8px 24px rgb(93 135 255 / 14%);
    transform: translateY(-2px);
  }

  .mc-head {
    display: flex;
    gap: 10px;
    align-items: center;
    justify-content: space-between;
  }

  .mc-name {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    font-size: 15px;
    font-weight: 600;
    color: var(--app-text-1);
    text-decoration: none;
    text-overflow: ellipsis;
    white-space: nowrap;
    transition: color 0.18s;

    &:hover {
      color: var(--app-primary);
      text-decoration: underline;
    }
  }

  .mc-version {
    flex-shrink: 0;
    padding: 1px 8px;
    font-size: 11px;
    color: var(--app-primary);
    background: var(--app-primary-soft);
    border-radius: 999px;
  }

  .mc-sub {
    overflow: hidden;
    font-size: 11.5px;
    color: var(--app-text-3);
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .mc-tags {
    display: flex;
    gap: 8px;
    align-items: center;
  }

  .mc-date {
    font-size: 11.5px;
    color: var(--app-text-3);
  }

  .mc-desc {
    display: -webkit-box;
    min-height: 57px;
    margin: 0;
    overflow: hidden;
    font-size: 12.5px;
    line-height: 1.65;
    color: var(--app-text-2);
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 3;
  }

  .mc-actions {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    align-items: center;
    padding-top: 8px;
    margin-top: auto;
    border-top: 1px dashed var(--app-border);
  }
}

/* ---------- 已安装插件：来源分类筛选 ---------- */
.origin-bar {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  align-items: center;
  padding: 2px 0 4px;
}

.origin-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 12px;
  font-size: 12px;
  font-weight: 500;
  color: var(--app-text-2);
  cursor: pointer;
  background: var(--app-bg-soft, rgb(148 163 184 / 8%));
  border: 1px solid var(--app-border, rgb(148 163 184 / 22%));
  border-radius: 999px;
  transition: all 0.18s ease;

  &:hover {
    border-color: rgb(99 102 241 / 45%);
  }

  &.on {
    color: var(--app-text-1);
    background: rgb(99 102 241 / 10%);
    border-color: rgb(99 102 241 / 55%);
  }

  .origin-dot {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: #94a3b8;
  }

  &.builtin .origin-dot {
    background: #6366f1;
  }

  .origin-count {
    padding: 0 6px;
    font-size: 11px;
    font-weight: 700;
    font-variant-numeric: tabular-nums;
    color: var(--app-text-3);
    background: rgb(148 163 184 / 14%);
    border-radius: 999px;
  }
}

.origin-tip {
  margin-left: auto;
  font-size: 11.5px;
  color: var(--app-text-3);
}

.pc-builtin-tip {
  margin-left: auto;
  font-size: 11.5px;
  color: var(--app-text-3);
}

/* ---------- 已安装：市场插件分组 ---------- */
.installed-panel {
  position: relative;
  z-index: 1;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.installed-market {
  display: flex;
  flex-direction: column;
  gap: 12px;

  .im-head {
    display: flex;
    gap: 10px;
    align-items: center;
    flex-wrap: wrap;
  }

  .im-title {
    font-size: 13.5px;
    font-weight: 600;
    color: var(--app-text-1);
  }

  .im-sub {
    font-size: 11.5px;
    color: var(--app-text-3);
  }

  .im-sync {
    margin-left: auto;
  }
}

/* ---------- 已安装市场插件：有效性筛选条 ---------- */
.eff-bar {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  padding: 2px 0 4px;
}

.eff-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 12px;
  font-size: 12px;
  font-weight: 500;
  color: var(--app-text-2);
  cursor: pointer;
  background: var(--app-bg-soft, rgb(148 163 184 / 8%));
  border: 1px solid var(--app-border, rgb(148 163 184 / 22%));
  border-radius: 999px;
  transition: all 0.18s ease;

  &:hover {
    border-color: rgb(99 102 241 / 45%);
  }

  .eff-dot {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: currentcolor;
    opacity: 0.85;
  }

  .eff-count {
    padding: 0 6px;
    font-size: 11px;
    font-weight: 700;
    font-variant-numeric: tabular-nums;
    color: var(--app-text-1);
    background: rgb(148 163 184 / 18%);
    border-radius: 999px;
  }

  &.on {
    color: #fff;
    border-color: transparent;
    box-shadow: 0 2px 10px rgb(15 23 42 / 12%);

    .eff-count {
      color: inherit;
      background: rgb(255 255 255 / 26%);
    }
  }

  &.all.on { background: linear-gradient(135deg, #6366f1, #8b5cf6); }
  &.ready.on { background: linear-gradient(135deg, #16a34a, #22c55e); }
  &.sdk.on { background: linear-gradient(135deg, #d97706, #f59e0b); }
  &.gui.on { background: linear-gradient(135deg, #64748b, #94a3b8); }
  &.duplicate.on { background: linear-gradient(135deg, #9f1239, #e11d48); }
}

/* ---------- 已安装市场插件：有效性徽章 ---------- */
.eff-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 10px;
  font-size: 11.5px;
  font-weight: 600;
  border: 1px solid transparent;
  border-radius: 999px;
  width: fit-content;

  &.ready {
    color: #15803d;
    background: rgb(34 197 94 / 12%);
    border-color: rgb(34 197 94 / 30%);
  }

  &.sdk {
    color: #b45309;
    background: rgb(245 158 11 / 12%);
    border-color: rgb(245 158 11 / 32%);
  }

  &.gui {
    color: #64748b;
    background: rgb(100 116 139 / 10%);
    border-color: rgb(100 116 139 / 24%);
  }

  &.duplicate {
    color: #9f1239;
    background: rgb(225 29 72 / 10%);
    border-color: rgb(225 29 72 / 26%);
  }
}

.eff-reason {
  margin: 6px 0 0;
  font-size: 11px;
  line-height: 1.5;
  color: var(--app-text-3);
}

.plugin-grid {
  position: relative;
  z-index: 1;
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
  gap: 16px;
}

.plugin-card {
  display: flex;
  flex-direction: column;
  overflow: hidden;
  padding: 18px 20px;
  transition: all 0.2s;

  &::before {
    position: absolute;
    top: 0;
    right: 0;
    left: 0;
    height: 2px;
    content: '';
    background: linear-gradient(90deg, #38bdf8 0%, #6366f1 100%);
    opacity: 0;
    transition: opacity 0.2s;
  }

  &:hover {
    border-color: rgb(93 135 255 / 45%);
    box-shadow: 0 8px 24px rgb(93 135 255 / 14%);
    transform: translateY(-2px);

    &::before {
      opacity: 1;
    }
  }

  &.disabled {
    opacity: 0.62;
  }

  .pc-head {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 10px;
  }

  .pc-title-wrap {
    display: flex;
    align-items: center;
    gap: 10px;
    min-width: 0;
  }

  .pc-icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 34px;
    height: 34px;
    color: #fff;
    background: linear-gradient(135deg, #38bdf8 0%, #6366f1 100%);
    border-radius: 9px;
    flex-shrink: 0;
    box-shadow: 0 4px 10px rgb(99 102 241 / 22%);

    &.tool {
      background: linear-gradient(135deg, #34d399 0%, #0ea5e9 100%);
      box-shadow: 0 4px 10px rgb(14 165 233 / 22%);
    }
  }

  .pc-name {
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 14px;
    font-weight: 600;
    color: #1e293b;
  }

  .pc-version {
    font-size: 11px;
    font-weight: 500;
    color: #94a3b8;
  }

  .pc-sub {
    font-size: 11px;
    color: #94a3b8;
  }

  .pc-tags {
    display: flex;
    align-items: center;
    gap: 6px;
    margin-top: 12px;
  }

  .pc-author {
    font-size: 11px;
    color: #94a3b8;
  }

  .pc-desc {
    margin: 10px 0 8px;
    font-size: 12.5px;
    color: #64748b;
    line-height: 1.6;
  }

  .pc-prompt {
    flex: 1;
    max-height: 84px;
    overflow: hidden;
    padding: 8px 10px;
    font-size: 12px;
    color: #606266;
    line-height: 1.6;
    white-space: pre-wrap;
    background: rgb(248 250 252 / 70%);
    border: 1px solid rgb(148 163 184 / 14%);
    border-radius: 8px;
    display: -webkit-box;
    -webkit-line-clamp: 3;
    -webkit-box-orient: vertical;
  }

  .pc-tools {
    flex: 1;
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }

  .tool-chip {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 3px 9px;
    font-size: 11.5px;
    color: #0369a1;
    background: rgb(14 165 233 / 8%);
    border: 1px solid rgb(14 165 233 / 18%);
    border-radius: 999px;
  }

  .pc-empty-tip {
    font-size: 12px;
    color: #94a3b8;
  }

  .pc-actions {
    display: flex;
    justify-content: flex-end;
    gap: 2px;
    margin-top: 12px;
    padding-top: 10px;
    border-top: 1px dashed rgb(148 163 184 / 20%);
  }
}

.mono {
  font-family: 'JetBrains Mono', 'Cascadia Code', Consolas, monospace;
}

.upload-area {
  :deep(.el-upload-dragger) {
    padding: 26px 16px;
    border-radius: 12px;
    border: 1.5px dashed rgb(93 135 255 / 35%);
    background: linear-gradient(135deg, rgb(93 135 255 / 4%), rgb(124 92 252 / 4%));
    transition: all 0.2s;

    &:hover {
      border-color: #5d87ff;
      background: rgb(93 135 255 / 8%);
    }
  }

  .upload-icon {
    font-size: 38px;
    color: #5d87ff;
  }

  .upload-text {
    margin-top: 8px;
    font-size: 13px;
    color: #475569;

    em {
      color: #5d87ff;
      font-style: normal;
      font-weight: 600;
    }
  }

  .upload-tip {
    margin-top: 4px;
    font-size: 11.5px;
    color: #94a3b8;
  }
}

.picked-file {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 12px;
  padding: 9px 12px;
  font-size: 12.5px;
  color: #1e293b;
  background: rgb(14 165 233 / 7%);
  border: 1px solid rgb(14 165 233 / 18%);
  border-radius: 10px;

  .fsize {
    margin-left: auto;
    color: #94a3b8;
    font-size: 11.5px;
  }
}

.divider-text {
  font-size: 12px;
  color: #94a3b8;
}

.sample-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.form-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 16px;
}

.form-tip {
  width: 100%;
  margin-top: 2px;
  font-size: 11.5px;
  color: #94a3b8;
  line-height: 1.5;

  code {
    padding: 0 3px;
    color: #5d87ff;
    background: rgb(93 135 255 / 8%);
    border-radius: 3px;
  }
}

.mono-input :deep(textarea) {
  font-family: 'JetBrains Mono', 'Cascadia Code', Consolas, monospace;
  font-size: 12px;
}

.detail-body {
  display: flex;
  flex-direction: column;
  gap: 6px;

  .detail-meta {
    display: flex;
    align-items: center;
    gap: 8px;
  }

  .detail-key {
    font-size: 11.5px;
    color: #94a3b8;
  }

  .detail-desc {
    margin: 6px 0 4px;
    font-size: 12.5px;
    color: #64748b;
    line-height: 1.6;
  }

  .detail-title {
    margin: 14px 0 8px;
    font-size: 13px;
    font-weight: 600;
    color: #1e293b;

    &::before {
      display: inline-block;
      width: 3px;
      height: 12px;
      margin-right: 6px;
      content: '';
      background: linear-gradient(180deg, #38bdf8 0%, #6366f1 100%);
      border-radius: 2px;
      vertical-align: -1px;
    }
  }

  .detail-tool {
    padding: 10px 12px;
    margin-bottom: 8px;
    background: rgb(248 250 252 / 70%);
    border: 1px solid rgb(148 163 184 / 16%);
    border-radius: 10px;
  }

  .dt-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
  }

  .dt-name {
    font-size: 12px;
    color: #0369a1;
  }

  .dt-desc {
    margin-top: 3px;
    font-size: 12px;
    color: #64748b;
  }

  .dt-request {
    margin-top: 5px;
    font-size: 11.5px;
    color: #94a3b8;
    word-break: break-all;
  }
}

.code-block {
  margin: 0;
  padding: 10px 12px;
  max-height: 220px;
  overflow: auto;
  font-family: 'JetBrains Mono', 'Cascadia Code', Consolas, monospace;
  font-size: 11.5px;
  line-height: 1.65;
  color: #334155;
  white-space: pre-wrap;
  word-break: break-all;
  background: #f8fafc;
  border: 1px solid rgb(148 163 184 / 16%);
  border-radius: 8px;

  &.result-block {
    margin-top: 8px;
    background: rgb(14 165 233 / 5%);
    border-color: rgb(14 165 233 / 18%);
  }

  &.result-block.error {
    color: #b91c1c;
    background: rgb(248 113 113 / 7%);
    border-color: rgb(248 113 113 / 25%);
  }

  &.preview-block {
    margin-top: 8px;
  }
}
</style>
