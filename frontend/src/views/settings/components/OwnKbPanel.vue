<template>
  <div class="own-panel">
    <div v-if="!activeKb" class="panel-toolbar">
      <div class="stat-row">
        <span class="stat-chip"><b>{{ kbList.length }}</b> 知识库</span>
        <span class="stat-chip"><b>{{ totals.documents }}</b> 文档</span>
        <span class="stat-chip"><b>{{ totals.chunks }}</b> 切片</span>
        <span class="stat-chip"><b>{{ totals.qa }}</b> 问答</span>
        <span
          v-if="meta"
          class="vector-chip"
          :class="{ on: meta.vector.ok, off: !meta.vector.ok }"
          :title="meta.vector.message"
        >
          <i class="vector-dot" />
          Weaviate · {{ meta.vector.ok ? '已连接' : '未连接' }}
        </span>
        <span v-if="meta" class="stat-tip">
          支持 {{ meta.extensions.length }} 种格式 · 单文件 ≤ {{ meta.max_size_mb }}MB
        </span>
      </div>
      <div class="panel-actions">
        <el-button :icon="Refresh" circle size="small" :loading="loading" @click="loadAll" />
        <el-button type="primary" :icon="Plus" @click="openCreate">新建知识库</el-button>
      </div>
    </div>

    <div v-if="!activeKb" class="kb-gallery">
      <button
        v-for="kb in kbList"
        :key="kb.id"
        type="button"
        class="kb-card"
        @click="selectKb(kb.id)"
      >
        <div class="kb-card-head">
          <span class="kb-card-icon" :class="kb.kb_type">
            <el-icon :size="18">
              <component :is="kb.kb_type === 'qa' ? ChatDotRound : Document" />
            </el-icon>
          </span>
          <div class="kb-card-title">
            <strong>{{ kb.name }}</strong>
            <span class="kb-type" :class="kb.kb_type">
              {{ kb.kb_type === 'qa' ? '问答' : '文档' }}
            </span>
          </div>
          <span class="kb-state" :class="{ off: !kb.enabled }" />
        </div>

        <p class="kb-card-desc">{{ kb.description || '暂无描述' }}</p>

        <div class="kb-card-stats">
          <div class="kb-stat">
            <b>{{ kb.kb_type === 'qa' ? kb.qa_count : kb.document_count }}</b>
            <span>{{ kb.kb_type === 'qa' ? '问答' : '文档' }}</span>
          </div>
          <div v-if="kb.kb_type !== 'qa'" class="kb-stat">
            <b>{{ kb.chunk_count }}</b>
            <span>切片</span>
          </div>
          <div class="kb-stat">
            <b>{{ kb.embedding_model ? '向量' : '关键词' }}</b>
            <span>检索方式</span>
          </div>
        </div>

        <div class="kb-card-foot">
          <span class="kb-card-model">{{ kb.embedding_model || '未配置嵌入模型' }}</span>
          <span class="kb-card-enter">
            进入管理
            <el-icon :size="12"><ArrowRight /></el-icon>
          </span>
        </div>
      </button>

      <button type="button" class="kb-card kb-card-add" @click="openCreate">
        <span class="kb-add-icon"><el-icon :size="20"><Plus /></el-icon></span>
        <strong>新建知识库</strong>
        <span>创建文档型或问答型知识库</span>
      </button>
    </div>

    <section v-else class="kb-workspace">
        <header class="ws-head">
          <div class="ws-title">
            <el-button link class="ws-back" :icon="ArrowLeft" @click="backToList">
              全部知识库
            </el-button>
            <span class="ws-divider" />
            <strong>{{ activeKb.name }}</strong>
            <el-tag :type="activeKb.kb_type === 'qa' ? 'warning' : 'primary'" size="small" effect="light">
              {{ activeKb.kb_type_label }}
            </el-tag>
            <el-tag :type="activeKb.enabled ? 'success' : 'info'" size="small" effect="plain">
              {{ activeKb.enabled ? 'Agent 可检索' : '已停用' }}
            </el-tag>
            <span class="ws-meta">{{ vectorSummary }}</span>
          </div>
          <div class="ws-actions">
            <el-switch
              v-model="activeKb.enabled"
              size="small"
              inline-prompt
              active-text="启用"
              inactive-text="停用"
              @change="onToggleEnabled"
            />
            <el-button link :icon="EditPen" @click="openEdit">编辑</el-button>
            <el-button link type="danger" :icon="Delete" @click="removeKb">删除</el-button>
          </div>
        </header>

        <div class="ws-tabs">
          <button
            v-for="tab in tabs"
            :key="tab.key"
            type="button"
            class="ws-tab"
            :class="{ active: activeTab === tab.key }"
            @click="activeTab = tab.key"
          >
            <el-icon :size="15"><component :is="tab.icon" /></el-icon>
            <span>{{ tab.label }}</span>
            <b v-if="tab.count !== undefined">{{ tab.count }}</b>
          </button>
        </div>

        <div v-if="activeTab === 'docs'" class="ws-panel">
          <div class="ws-card">
            <div class="ws-card-title">
              <strong>文档管理</strong>
              <span>查看已入库文档、切片数量、解析与向量索引状态</span>
            </div>
            <el-table
              v-if="documents.length"
              :data="documents"
              size="default"
              class="doc-table"
              row-key="id"
            >
              <el-table-column label="文档" min-width="240">
                <template #default="{ row }">
                  <div class="doc-name doc-name-clickable" @click="openDocPreview(row)">
                    <el-icon :size="15"><Document /></el-icon>
                    <div class="doc-name-text">
                      <strong>{{ row.title || row.filename }}</strong>
                      <small>{{ row.filename }}</small>
                    </div>
                  </div>
                </template>
              </el-table-column>
              <el-table-column label="大小" width="100">
                <template #default="{ row }">{{ formatSize(row.size_bytes) }}</template>
              </el-table-column>
              <el-table-column label="切片" width="80">
                <template #default="{ row }">{{ row.chunk_count }}</template>
              </el-table-column>
              <el-table-column label="解析设置" width="150">
                <template #default="{ row }">
                  <el-tooltip
                    placement="top"
                    :content="docSettingTitle(row)"
                  >
                    <div class="doc-setting">
                      <span class="doc-engine">{{ engineLabel(row.parser_engine) }}</span>
                      <span class="doc-chunk">
                        {{ row.chunk_size }} 字 / 重叠 {{ row.chunk_overlap }} ·
                        {{ strategyLabel(row.chunk_strategy) }}
                      </span>
                    </div>
                  </el-tooltip>
                </template>
              </el-table-column>
              <el-table-column label="状态" width="100">
                <template #default="{ row }">
                  <el-tag
                    :type="row.status === 'ready' ? 'success' : row.status === 'parsing' ? 'warning' : 'danger'"
                    size="small"
                    effect="plain"
                  >
                    {{ row.status === 'ready' ? '可检索' : row.status === 'parsing' ? '解析中' : '解析失败' }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column label="向量索引" width="110">
                <template #default="{ row }">
                  <el-tooltip
                    :disabled="!row.vector_error"
                    :content="row.vector_error"
                    placement="top"
                  >
                    <el-tag :type="vectorTagType(row.vector_status)" size="small" effect="light">
                      {{ vectorTagText(row.vector_status) }}
                    </el-tag>
                  </el-tooltip>
                </template>
              </el-table-column>
              <el-table-column label="上传时间" width="160">
                <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
              </el-table-column>
              <el-table-column label="操作" width="180" align="right">
                <template #default="{ row }">
                  <el-button
                    link
                    type="primary"
                    :disabled="row.status === 'parsing'"
                    @click="openReparse(row)"
                  >
                    重建
                  </el-button>
                  <el-button link type="danger" @click="removeDoc(row)">删除</el-button>
                </template>
              </el-table-column>
            </el-table>
            <div v-else class="ws-empty">
              <el-icon :size="30"><FolderOpened /></el-icon>
              <strong>这个知识库还没有文档</strong>
              <span>切换到「上传文档」上传运维手册或排障记录，即可被检索</span>
              <el-button type="primary" plain :icon="UploadFilled" @click="activeTab = 'upload'">
                去上传文档
              </el-button>
            </div>
          </div>
        </div>

        <div v-else-if="activeTab === 'upload'" class="ws-panel">
          <div class="ws-card">
            <div class="ws-card-title">
              <strong>上传文档</strong>
              <span>上传到「{{ activeKb?.name }}」，解析、切片后写入向量库并立即参与检索</span>
              <el-dropdown
                class="add-doc-dropdown"
                trigger="click"
                :disabled="uploading"
                @command="handleImportCommand"
              >
                <el-button type="primary" :disabled="uploading">
                  <el-icon><Plus /></el-icon>
                  添加文档
                  <el-icon class="add-doc-caret"><ArrowDown /></el-icon>
                </el-button>
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item command="file">
                      <el-icon><Document /></el-icon>上传文档
                    </el-dropdown-item>
                    <el-dropdown-item command="folder">
                      <el-icon><FolderOpened /></el-icon>上传文件夹
                    </el-dropdown-item>
                    <el-dropdown-item command="webpage">
                      <el-icon><Link /></el-icon>导入网页
                    </el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
            </div>

            <div v-if="webpageInputVisible" class="webpage-form">
              <el-input
                v-model="webpageUrl"
                class="webpage-input"
                :placeholder="webpagePlaceholder"
                clearable
                :disabled="importingWebpage"
                @keyup.enter="importWebpage"
              />
              <el-button
                type="primary"
                :loading="importingWebpage"
                :disabled="!webpageUrl.trim()"
                @click="importWebpage"
              >
                {{ importingWebpage ? '正在抓取…' : '导入网页' }}
              </el-button>
              <el-button :disabled="importingWebpage" @click="webpageInputVisible = false">
                取消
              </el-button>
            </div>

            <input
              ref="fileInputRef"
              class="hidden-file-input"
              type="file"
              multiple
              :accept="acceptAttr"
              @change="onNativeFilesPicked"
            />
            <input
              ref="folderInputRef"
              class="hidden-file-input"
              type="file"
              multiple
              v-bind="folderInputAttrs"
              @change="onNativeFilesPicked"
            />

            <div v-if="meta" class="format-block">
              <div class="format-title">支持的文档格式</div>
              <div class="format-list">
                <span v-for="ext in meta.extensions" :key="ext" class="format-chip">{{ ext }}</span>
              </div>
            </div>

            <ul class="upload-notes">
              <li>
                点击「添加文档」选择导入方式；上传时可在弹出的设置对话框中调整本次解析参数，
                默认沿用知识库配置（{{ activeKb?.chunk_size || 600 }} 字/片、重叠
                {{ activeKb?.chunk_overlap ?? 80 }} 字，解析引擎「{{ activeEngineLabel }}」）
              </li>
              <li>上传文件夹会递归收集其中的文件，逐个解析入库</li>
              <li>配置嵌入模型后切片会写入 Weaviate；未配置时自动使用关键词检索</li>
              <li>解析完成后可在「文档管理」查看切片预览，在「检索测试」验证召回</li>
              <li>PDF 需使用「自动解析」或「深度解析」引擎，扫描件请先转成可复制文本的 PDF</li>
              <li v-if="activeKb?.enable_multimodal" class="multimodal-on">
                多模态图像处理已开启（{{ activeKb.vlm_model || '视觉模型' }}）：
                文档内图片与 png/jpg 等图片文件会生成中文描述后入库
              </li>
              <li v-else>
                多模态未开启：仅解析文字；如需让图片内容可被检索，请在知识库设置中开启图像处理
              </li>
            </ul>
          </div>
        </div>

        <div v-else-if="activeTab === 'settings'" class="ws-panel">
          <div class="ws-card parser-settings-card">
            <div class="settings-page-head">
              <div class="settings-page-title">
                <strong>全局解析设置</strong>
                <span>知识库级默认值，应用于新上传的文档与导入的网页</span>
              </div>
              <span class="settings-scope-tag">仅影响新入库内容</span>
            </div>

            <section class="settings-section">
              <div class="settings-section-head">
                <span class="settings-section-icon"><el-icon><Cpu /></el-icon></span>
                <div>
                  <strong>解析引擎</strong>
                  <span>为不同文件类型选择解析方式，未配置的类型使用内置解析</span>
                </div>
              </div>
              <div class="parser-routing">
                <div class="parser-routing-list">
                  <div
                    v-for="group in parserFileGroups"
                    :key="group.key"
                    class="parser-routing-row"
                    :data-ext="fileGroupBadge(group)"
                    :style="{ '--parser-accent': fileGroupAccent(group) }"
                  >
                    <div class="parser-routing-meta">
                      <strong>{{ group.label }}</strong>
                      <span>{{ group.extensions.map((ext) => `.${ext}`).join(' / ') }}</span>
                    </div>
                    <el-select
                      :model-value="groupEngine(group)"
                      size="default"
                      class="parser-routing-select"
                      @update:model-value="setGroupEngine(group, $event)"
                    >
                      <el-option
                        v-for="item in engineOptionsForGroup(group)"
                        :key="item.value"
                        :label="
                          item.value === parserDefaultEngine ? `${item.label}（默认）` : item.label
                        "
                        :value="item.value"
                      />
                    </el-select>
                  </div>
                </div>
              </div>
            </section>

            <section class="settings-section">
              <div class="settings-section-head">
                <span class="settings-section-icon"><el-icon><Scissor /></el-icon></span>
                <div>
                  <strong>切片配置</strong>
                  <span>控制入库文本的切分粒度、上下文重叠与分隔优先级</span>
                </div>
              </div>
              <div class="settings-grid settings-panel-grid">
                <div class="setting-field">
                  <span class="field-label">分块策略</span>
                  <el-select v-model="settingsForm.chunk_strategy" size="default">
                    <el-option
                      v-for="item in chunkStrategies"
                      :key="item.value"
                      :label="item.label"
                      :value="item.value"
                    />
                  </el-select>
                  <span class="setting-hint">{{ optionHint(chunkStrategies, settingsForm.chunk_strategy) }}</span>
                </div>
                <div class="setting-field">
                  <span class="field-label">分块大小（字）</span>
                  <el-input-number
                    v-model="settingsForm.chunk_size"
                    :min="100"
                    :max="4000"
                    :step="100"
                    controls-position="right"
                    class="setting-number"
                  />
                  <span class="setting-hint">每个切片的目标字数</span>
                </div>
                <div class="setting-field">
                  <span class="field-label">分块重叠（字）</span>
                  <el-input-number
                    v-model="settingsForm.chunk_overlap"
                    :min="0"
                    :max="Math.max(0, settingsForm.chunk_size - 1)"
                    :step="10"
                    controls-position="right"
                    class="setting-number"
                  />
                  <span class="setting-hint">相邻切片保留的上下文</span>
                </div>
                <div class="setting-field setting-wide">
                  <span class="field-label">分块分隔符</span>
                  <SeparatorSelect v-model="settingsForm.separators" />
                  <span class="setting-hint">按顺序递归切分，留空使用系统默认（段落 → 换行 → 句子）</span>
                </div>
              </div>
            </section>

            <section class="settings-section">
              <div class="settings-section-head">
                <span class="settings-section-icon"><el-icon><Picture /></el-icon></span>
                <div>
                  <strong>图像处理</strong>
                  <span>用视觉模型描述文档图片，让图片内容也能被检索</span>
                </div>
              </div>
              <div class="multimodal-box settings-multimodal">
                <div class="multimodal-head">
                  <div class="multimodal-toggle">
                    <el-switch v-model="settingsForm.enable_multimodal" />
                    <div class="multimodal-copy">
                      <strong>开启图像处理</strong>
                      <span>文档内图片会先生成中文描述，再随正文切片入库</span>
                    </div>
                  </div>
                  <el-select
                    v-model="settingsForm.vlm_model_id"
                    :disabled="!settingsForm.enable_multimodal || !hasVisionModels"
                    placeholder="选择 VLM 视觉模型"
                    size="default"
                    class="multimodal-select"
                  >
                    <el-option v-for="m in visionModels" :key="m.id" :label="m.name" :value="m.id">
                      <div class="option-row">
                        <strong>{{ m.name }}</strong>
                        <small>{{ m.provider }} · {{ m.model }}</small>
                      </div>
                    </el-option>
                  </el-select>
                </div>
                <div v-if="settingsForm.enable_multimodal && !hasVisionModels" class="setting-hint warn">
                  当前没有可用的视觉模型，请先在「模型配置」中添加（如 qwen-vl、gpt-4o、glm-4v）
                </div>
              </div>
            </section>

            <div class="settings-tip">
              <el-icon><InfoFilled /></el-icon>
              <div>
                <p>修改仅影响新入库的文档与网页，已入库文档保持原有切片不变。</p>
                <p>上传时可在「上传文档设置」中针对本次上传覆盖默认值；分块大小建议 300~1000 字。</p>
              </div>
            </div>

            <div class="settings-actions">
              <span class="settings-actions-hint">保存后对后续入库生效</span>
              <el-button type="primary" :loading="savingSettings" @click="saveSettings">
                保存设置
              </el-button>
            </div>
          </div>
        </div>

        <div v-else-if="activeTab === 'qa'" class="ws-panel">
          <div class="ws-card">
            <div class="ws-card-title">
              <strong>问答管理</strong>
              <span>维护标准问答对，命中后直接返回答案，适合 FAQ、话术与处置口径</span>
              <el-button type="primary" plain :icon="Plus" class="qa-add" @click="openQaDialog()">
                新增问答
              </el-button>
            </div>
            <el-table v-if="qaPairs.length" :data="qaPairs" size="default" row-key="id">
              <el-table-column label="问题" min-width="220">
                <template #default="{ row }">
                  <span class="qa-question">{{ row.question }}</span>
                </template>
              </el-table-column>
              <el-table-column label="答案" min-width="280">
                <template #default="{ row }">
                  <span class="qa-answer">{{ row.answer }}</span>
                </template>
              </el-table-column>
              <el-table-column label="更新时间" width="160">
                <template #default="{ row }">{{ formatTime(row.updated_at || row.created_at) }}</template>
              </el-table-column>
              <el-table-column label="操作" width="120" align="right">
                <template #default="{ row }">
                  <el-button link type="primary" @click="openQaDialog(row)">编辑</el-button>
                  <el-button link type="danger" @click="removeQa(row)">删除</el-button>
                </template>
              </el-table-column>
            </el-table>
            <div v-else class="ws-empty">
              <el-icon :size="30"><ChatDotRound /></el-icon>
              <strong>还没有问答对</strong>
              <span>把常见的排障问题与标准答案维护进来，检索时会直接命中答案</span>
              <el-button type="primary" plain :icon="Plus" @click="openQaDialog()">
                新增问答
              </el-button>
            </div>
          </div>
        </div>

        <div v-else-if="activeTab === 'search'" class="ws-panel">
          <div class="ws-card">
            <div class="ws-card-title">
              <strong>检索设置</strong>
              <span>验证召回效果，命中内容与 Agent 看到的一致</span>
            </div>
            <div class="search-form">
              <div class="search-field">
                <span class="field-label">检索范围</span>
                <el-select
                  v-model="searchScopes"
                  multiple
                  collapse-tags
                  collapse-tags-tooltip
                  placeholder="留空表示检索全部已启用知识库"
                  class="scope-select"
                >
                  <el-option v-for="kb in kbList" :key="kb.id" :label="kb.name" :value="kb.id" />
                </el-select>
              </div>
              <div class="search-field">
                <span class="field-label">问题</span>
                <el-input
                  v-model="question"
                  type="textarea"
                  :rows="3"
                  resize="none"
                  placeholder="输入一个运维问题，例如：数据库连接池超时怎么排查"
                  @keyup.enter.exact="onSearch"
                />
              </div>
              <div class="search-actions">
                <el-button type="primary" :icon="Search" :loading="searching" @click="onSearch">
                  开始检索
                </el-button>
                <span class="search-hint">返回相似度最高的 5 条结果</span>
              </div>
            </div>
          </div>

          <div class="ws-card">
            <div class="ws-card-title">
              <strong>检索结果</strong>
              <span v-if="searchResult">
                命中 {{ searchResult.hits.length }} 条 · 扫描 {{ searchResult.scanned }} 个切片 ·
                耗时 {{ searchResult.elapsed_ms }}ms
              </span>
              <span v-else>输入问题后点击「开始检索」</span>
              <el-tag
                v-if="searchResult"
                :type="searchResult.mode === 'vector' ? 'success' : searchResult.mode === 'hybrid' ? 'warning' : 'info'"
                size="small"
                effect="light"
                class="mode-tag"
              >
                {{ searchModeText(searchResult.mode) }}
              </el-tag>
            </div>

            <div v-if="!searchResult" class="ws-empty">
              <el-icon :size="30"><Search /></el-icon>
              <strong>还没有检索记录</strong>
              <span>试试「数据库连接池超时怎么排查」这类贴近实际运维的问题</span>
            </div>
            <div v-else-if="!searchResult.hits.length" class="ws-empty">
              <el-icon :size="30"><Search /></el-icon>
              <strong>没有命中内容</strong>
              <span>换个问法，或补充相关文档后再试</span>
            </div>
            <div v-else class="hit-list">
              <div v-for="(hit, index) in searchResult.hits" :key="hit.chunk_id" class="hit">
                <div class="hit-head">
                  <span class="hit-index">#{{ index + 1 }}</span>
                  <span class="hit-source">{{ hit.doc_title || hit.filename }}</span>
                  <span v-if="hit.kb_type === 'qa'" class="hit-kind">问答命中</span>
                  <span v-else class="hit-ordinal">第 {{ hit.ordinal }} 切片</span>
                  <span class="hit-retrieval">{{ hit.retrieval === 'vector' ? '向量' : '关键词' }}</span>
                  <span class="hit-score">{{ hit.score.toFixed(2) }}</span>
                </div>
                <div class="score-bar">
                  <i :style="{ width: `${Math.max(6, Math.round(hit.score * 100))}%` }" />
                </div>
                <div v-if="hit.question" class="hit-question">问：{{ hit.question }}</div>
                <p class="hit-content">{{ hit.content }}</p>
                <div v-if="hit.matched_terms.length" class="hit-terms">
                  <span v-for="term in hit.matched_terms.slice(0, 8)" :key="term" class="term">
                    {{ term }}
                  </span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

    <el-dialog
      v-model="dialogVisible"
      :title="editing ? '编辑知识库' : '新建知识库'"
      width="580px"
      append-to-body
      class="kb-dialog"
    >
      <el-form label-position="top" @submit.prevent>
        <el-form-item label="知识库类型" required>
          <div class="type-grid">
            <button
              v-for="item in kbTypeOptions"
              :key="item.value"
              type="button"
              class="type-card"
              :class="{ active: dialogForm.kb_type === item.value, locked: contentLocked }"
              :disabled="contentLocked"
              @click="dialogForm.kb_type = item.value"
            >
              <span class="type-icon">
                <el-icon :size="17"><component :is="item.icon" /></el-icon>
              </span>
              <div class="type-text">
                <strong>{{ item.label }}</strong>
                <small>{{ item.description }}</small>
              </div>
              <el-icon v-if="dialogForm.kb_type === item.value" class="type-check" :size="16">
                <CircleCheckFilled />
              </el-icon>
            </button>
          </div>
        </el-form-item>

        <el-form-item label="Embedding 嵌入模型" :required="hasEmbeddingModels">
          <el-select
            v-model="dialogForm.embedding_model_id"
            class="model-select"
            placeholder="选择用于向量化的嵌入模型"
            :disabled="contentLocked || !hasEmbeddingModels"
            clearable
          >
            <el-option
              v-for="model in embeddingModels"
              :key="model.id"
              :label="`${model.name} · ${model.model}`"
              :value="model.id"
            >
              <div class="model-option">
                <strong>{{ model.name }}</strong>
                <small>{{ model.model }}</small>
              </div>
            </el-option>
          </el-select>
          <div v-if="hasEmbeddingModels" class="field-tip">
            文档/问答会转换成向量写入 Weaviate（{{ meta?.vector.ok ? '已连接' : meta?.vector.url || '未连接' }}）；
            留空则仅使用关键词检索
          </div>
          <div v-else class="field-tip warn">
            尚未配置 Embedding 模型，请先在「模型配置」中添加 text-embedding-v3 等嵌入模型
          </div>
        </el-form-item>

        <el-form-item label="知识库名称" required>
          <el-input
            v-model="dialogForm.name"
            maxlength="64"
            show-word-limit
            placeholder="例如：支付服务排障手册"
          />
        </el-form-item>
        <el-form-item label="描述">
          <el-input
            v-model="dialogForm.description"
            type="textarea"
            :rows="3"
            maxlength="200"
            show-word-limit
            placeholder="这个知识库收录什么内容，便于团队识别"
          />
        </el-form-item>
        <el-form-item label="分块设置">
          <div class="settings-grid dialog-grid">
            <div class="setting-field">
              <span class="field-label">分块策略</span>
              <el-select v-model="dialogForm.chunk_strategy" size="default">
                <el-option
                  v-for="item in chunkStrategies"
                  :key="item.value"
                  :label="item.label"
                  :value="item.value"
                />
              </el-select>
            </div>
            <div class="setting-field">
              <span class="field-label">分块大小（字）</span>
              <el-input-number
                v-model="dialogForm.chunk_size"
                :min="100"
                :max="4000"
                :step="100"
                controls-position="right"
                class="setting-number"
              />
            </div>
            <div class="setting-field">
              <span class="field-label">分块重叠（字）</span>
              <el-input-number
                v-model="dialogForm.chunk_overlap"
                :min="0"
                :max="Math.max(0, dialogForm.chunk_size - 1)"
                :step="10"
                controls-position="right"
                class="setting-number"
              />
            </div>
            <div class="setting-field setting-wide">
              <span class="field-label">分块分隔符</span>
              <SeparatorSelect v-model="dialogForm.separators" />
            </div>
          </div>
          <div class="field-tip">
            作为知识库默认值，上传文档时可单独覆盖；解析引擎在「解析设置」中按文件类型配置
          </div>
        </el-form-item>

        <el-form-item label="多模态图像处理">
          <div class="multimodal-box">
            <div class="multimodal-head">
              <el-switch v-model="dialogForm.enable_multimodal" />
              <span class="multimodal-label">开启图像理解</span>
              <el-select
                v-model="dialogForm.vlm_model_id"
                :disabled="!dialogForm.enable_multimodal || !hasVisionModels"
                placeholder="选择 VLM 视觉模型"
                size="default"
                class="multimodal-select"
              >
                <el-option
                  v-for="m in visionModels"
                  :key="m.id"
                  :label="m.name"
                  :value="m.id"
                >
                  <div class="option-row">
                    <strong>{{ m.name }}</strong>
                    <small>{{ m.provider }} · {{ m.model }}</small>
                  </div>
                </el-option>
              </el-select>
            </div>
            <div class="field-tip">
              开启后，上传文档中的图片与直接上传的图片会用视觉模型生成中文描述并随正文切片入库；
              需要先在上方「模型配置」中添加带视觉能力的模型（如 qwen-vl、gpt-4o、glm-4v）
            </div>
            <div v-if="dialogForm.enable_multimodal && !hasVisionModels" class="field-tip warn">
              当前没有可用的视觉模型，请先在模型配置中添加后再开启
            </div>
          </div>
        </el-form-item>

        <el-form-item label="允许 Agent 检索">
          <el-switch v-model="dialogForm.enabled" />
        </el-form-item>
        <div v-if="contentLocked" class="field-tip">
          知识库已有内容，类型与嵌入模型不可修改；如需更换请新建知识库后重新入库
        </div>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="dialogSaving" @click="submitDialog">
          {{ editing ? '保存' : '创建' }}
        </el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="uploadDialogVisible"
      title="上传文档设置"
      width="720px"
      append-to-body
      class="upload-dialog"
      :close-on-click-modal="false"
    >
      <div class="upload-file-block">
        <div class="upload-file-head">
          <strong>待上传文件（{{ pendingFiles.length }}）</strong>
          <el-upload
            :accept="acceptAttr"
            :auto-upload="false"
            :on-change="handleFilePicked"
            :show-file-list="false"
            multiple
          >
            <el-button link type="primary" size="small" :disabled="uploading">继续添加</el-button>
          </el-upload>
        </div>
        <ul class="upload-file-list">
          <li v-for="(file, index) in pendingFiles" :key="`${file.name}-${index}`">
            <el-icon><Document /></el-icon>
            <span class="upload-file-name" :title="file.name">{{ file.name }}</span>
            <small>{{ formatFileSize(file.size) }}</small>
            <el-button
              link
              type="danger"
              size="small"
              :disabled="uploading"
              @click="removePendingFile(index)"
            >
              移除
            </el-button>
          </li>
        </ul>
      </div>

      <div class="upload-dialog-settings">
        <div class="upload-dialog-settings-title">
          <strong>解析设置</strong>
          <span>预填知识库默认值，可针对本次上传调整</span>
        </div>
        <div class="parser-routing">
          <div class="parser-routing-head">
            <span class="field-label">解析引擎</span>
            <span class="setting-hint">
              为不同文件类型选择文档解析引擎。未配置的文件类型将使用内置解析引擎。
            </span>
          </div>
          <div class="parser-routing-list">
            <div
              v-for="group in uploadFileGroups"
              :key="group.key"
              class="parser-routing-row"
              :data-ext="fileGroupBadge(group)"
              :style="{ '--parser-accent': fileGroupAccent(group) }"
            >
              <div class="parser-routing-meta">
                <strong>{{ group.label }}</strong>
                <span>{{ group.extensions.map((ext) => `.${ext}`).join(' / ') }}</span>
              </div>
              <el-select v-model="uploadEngines[group.key]" class="parser-routing-select">
                <el-option
                  v-for="item in engineOptionsForGroup(group)"
                  :key="item.value"
                  :label="item.value === parserDefaultEngine ? `${item.label}（默认）` : item.label"
                  :value="item.value"
                />
              </el-select>
            </div>
          </div>
        </div>
        <div class="settings-grid">
          <div class="setting-field">
            <span class="field-label">分块策略</span>
            <el-select v-model="uploadForm.chunk_strategy" size="default">
              <el-option
                v-for="item in chunkStrategies"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
            <span class="setting-hint">{{ uploadStrategyHint }}</span>
          </div>
          <div class="setting-field">
            <span class="field-label">分块大小（字）</span>
            <el-input-number
              v-model="uploadForm.chunk_size"
              :min="100"
              :max="4000"
              :step="100"
              controls-position="right"
              class="setting-number"
            />
            <span class="setting-hint">每个切片的目标字数</span>
          </div>
          <div class="setting-field">
            <span class="field-label">分块重叠（字）</span>
            <el-input-number
              v-model="uploadForm.chunk_overlap"
              :min="0"
              :max="Math.max(0, uploadForm.chunk_size - 1)"
              :step="10"
              controls-position="right"
              class="setting-number"
            />
            <span class="setting-hint">相邻切片保留的上下文</span>
          </div>
          <div class="setting-field setting-wide">
            <span class="field-label">分块分隔符</span>
            <SeparatorSelect v-model="uploadForm.separators" />
            <span class="setting-hint">按顺序递归切分，留空使用系统默认（段落 → 换行 → 句子）</span>
          </div>
        </div>
      </div>

      <template #footer>
        <el-button @click="uploadDialogVisible = false">取消</el-button>
        <el-button
          type="primary"
          class="upload-confirm"
          :loading="uploading"
          :disabled="!pendingFiles.length"
          @click="confirmUpload"
        >
          {{ uploading ? '正在上传…' : `开始上传（${pendingFiles.length}）` }}
        </el-button>
      </template>
    </el-dialog>

    <!-- 重建知识（参考 WeKnora 重新解析）：预填上次解析配置，可调整后重建切片与向量 -->
    <el-dialog
      v-model="reparseDialogVisible"
      title="重建知识"
      width="720px"
      append-to-body
      class="reparse-dialog"
      :close-on-click-modal="false"
    >
      <el-alert
        v-if="reparseDoc"
        class="reparse-warn"
        :title="`将清空「${reparseDoc.title || reparseDoc.filename}」的现有 ${reparseDoc.chunk_count} 个切片，并按下方配置重新解析原文`"
        type="warning"
        :closable="false"
        show-icon
      />
      <el-alert
        v-else-if="reparseLegacy"
        class="reparse-warn"
        title="该文档为历史入库文档，未保留原始文件，无法重建知识；请删除后重新上传"
        type="error"
        :closable="false"
        show-icon
      />

      <!-- 仅在原文可用时展示解析配置；历史入库文档只显示错误提示 -->
      <div v-if="reparseDoc" class="upload-dialog-settings">
        <div class="upload-dialog-settings-title">
          <strong>解析配置</strong>
          <span>预填上次解析时使用的配置，可在此次重建时调整</span>
        </div>
        <div class="parser-routing">
          <div class="parser-routing-head">
            <span class="field-label">解析引擎</span>
            <span class="setting-hint">
              为不同文件类型选择文档解析引擎。未配置的文件类型将使用内置解析引擎。
            </span>
          </div>
          <div class="parser-routing-list">
            <div
              class="parser-routing-row"
              :data-ext="fileGroupBadge(reparseDocGroup)"
              :style="{ '--parser-accent': fileGroupAccent(reparseDocGroup) }"
            >
              <div class="parser-routing-meta">
                <strong>{{ reparseDocGroup.label }}</strong>
                <span>{{ reparseDocGroup.extensions.map((ext) => `.${ext}`).join(' / ') }}</span>
              </div>
              <el-select v-model="reparseForm.parser_engine" class="parser-routing-select">
                <el-option
                  v-for="item in reparseEngineOptions"
                  :key="item.value"
                  :label="item.value === parserDefaultEngine ? `${item.label}（默认）` : item.label"
                  :value="item.value"
                />
              </el-select>
            </div>
          </div>
        </div>
        <div class="settings-grid">
          <div class="setting-field">
            <span class="field-label">分块策略</span>
            <el-select v-model="reparseForm.chunk_strategy" size="default">
              <el-option
                v-for="item in chunkStrategies"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </el-select>
            <span class="setting-hint">{{ reparseStrategyHint }}</span>
          </div>
          <div class="setting-field">
            <span class="field-label">分块大小（字）</span>
            <el-input-number
              v-model="reparseForm.chunk_size"
              :min="100"
              :max="4000"
              :step="100"
              controls-position="right"
              class="setting-number"
            />
            <span class="setting-hint">每个切片的目标字数</span>
          </div>
          <div class="setting-field">
            <span class="field-label">分块重叠（字）</span>
            <el-input-number
              v-model="reparseForm.chunk_overlap"
              :min="0"
              :max="Math.max(0, reparseForm.chunk_size - 1)"
              :step="10"
              controls-position="right"
              class="setting-number"
            />
            <span class="setting-hint">相邻切片保留的上下文</span>
          </div>
          <div class="setting-field setting-wide">
            <span class="field-label">分块分隔符</span>
            <SeparatorSelect v-model="reparseForm.separators" />
            <span class="setting-hint">按顺序递归切分，留空使用系统默认（段落 → 换行 → 句子）</span>
          </div>
        </div>
      </div>

      <template #footer>
        <el-button @click="reparseDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="reparsing" @click="confirmReparse">
          {{ reparsing ? '正在重建…' : '确认并重建' }}
        </el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="qaDialogVisible"
      :title="qaEditing ? '编辑问答' : '新增问答'"
      width="560px"
      append-to-body
    >
      <el-form label-position="top" @submit.prevent>
        <el-form-item label="问题" required>
          <el-input
            v-model="qaForm.question"
            type="textarea"
            :rows="2"
            maxlength="1000"
            show-word-limit
            resize="none"
            placeholder="例如：数据库连接池超时应该怎么排查？"
          />
        </el-form-item>
        <el-form-item label="答案" required>
          <el-input
            v-model="qaForm.answer"
            type="textarea"
            :rows="5"
            maxlength="4000"
            show-word-limit
            resize="none"
            placeholder="填写标准处置步骤或口径，检索命中后会直接返回这段内容"
          />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="qaDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="qaSaving" @click="submitQa">保存</el-button>
      </template>
    </el-dialog>

    <!-- 点击文档名打开原格式预览（PDF 内嵌阅读器 / Word 转 HTML 等） -->
    <DocPreviewDialog
      v-model="docPreviewVisible"
      source="kb"
      session-id=""
      path=""
      :doc-id="docPreviewDocId"
      :filename="docPreviewName"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch, type Component } from 'vue'
import { ElMessage, ElMessageBox, type UploadFile } from 'element-plus'
import {
  ArrowDown,
  ArrowLeft,
  ArrowRight,
  ChatDotRound,
  CircleCheckFilled,
  Cpu,
  Delete,
  Document,
  EditPen,
  Files,
  FolderOpened,
  InfoFilled,
  Link,
  Picture,
  Plus,
  Refresh,
  Scissor,
  Search,
  Setting,
  UploadFilled
} from '@element-plus/icons-vue'
import {
  createOwnKnowledgeBase,
  createOwnKnowledgeQaPair,
  deleteOwnKnowledgeBase,
  deleteOwnKnowledgeDocument,
  deleteOwnKnowledgeQaPair,
  getOwnKnowledgeMeta,
  importOwnKnowledgeWebpage,
  listOwnKnowledgeBases,
  listOwnKnowledgeDocuments,
  listOwnKnowledgeQaPairs,
  reparseOwnKnowledgeDocument,
  searchOwnKnowledge,
  updateOwnKnowledgeBase,
  updateOwnKnowledgeQaPair,
  uploadOwnKnowledgeDocument
} from '@/api/ownKb'
import type {
  OwnKnowledgeBase,
  OwnKnowledgeDocument,
  OwnKnowledgeMeta,
  OwnKnowledgeParserRule,
  OwnKnowledgeQaPair,
  OwnKnowledgeSearchResult
} from '@/types'
import DocPreviewDialog from '@/views/chat/components/DocPreviewDialog.vue'
import SeparatorSelect from './SeparatorSelect.vue'

type PanelTab = 'docs' | 'upload' | 'qa' | 'search' | 'settings'

const kbList = ref<OwnKnowledgeBase[]>([])
const activeId = ref('')
const documents = ref<OwnKnowledgeDocument[]>([])
const qaPairs = ref<OwnKnowledgeQaPair[]>([])
const meta = ref<OwnKnowledgeMeta | null>(null)
const loading = ref(false)
const uploading = ref(false)
const webpageUrl = ref('')
const importingWebpage = ref(false)
// 占位符放在 script 中定义：vue-tsc 3.3.14 对含 "://" 的模板字面量属性存在解析缺陷
const webpagePlaceholder = 'https://example.com/docs/page.html'
const searching = ref(false)
const question = ref('')
const searchScopes = ref<string[]>([])
const searchResult = ref<OwnKnowledgeSearchResult | null>(null)
const activeTab = ref<PanelTab>('docs')

const dialogVisible = ref(false)
const editing = ref(false)
const dialogSaving = ref(false)
const dialogForm = reactive({
  name: '',
  description: '',
  enabled: true,
  kb_type: 'document' as 'document' | 'qa',
  embedding_model_id: '',
  chunk_size: 600,
  chunk_overlap: 80,
  chunk_strategy: 'auto',
  separators: [] as string[],
  enable_multimodal: false,
  vlm_model_id: ''
})

// 上传对话框：弹出时才展示解析设置，预填知识库默认值，可针对本次上传覆盖
const uploadDialogVisible = ref(false)
const pendingFiles = ref<File[]>([])
const uploadForm = reactive({
  chunk_size: 600,
  chunk_overlap: 80,
  chunk_strategy: 'auto',
  separators: [] as string[]
})
// 按待上传文件的实际类型分别选择解析引擎（参考 WeKnora 的上传解析配置）
const uploadEngines = reactive<Record<string, string>>({})

watch(uploadDialogVisible, (visible) => {
  if (!visible) {
    pendingFiles.value = []
    uploading.value = false
  }
})
// 继续添加文件时，为新出现的文件类型补上默认引擎
watch(pendingFiles, () => ensureUploadEngines(), { deep: true })

// WeKnora 式「添加文档」下拉入口：上传文档 / 上传文件夹 / 导入网页
const fileInputRef = ref<HTMLInputElement | null>(null)
const folderInputRef = ref<HTMLInputElement | null>(null)
const webpageInputVisible = ref(false)
// webkitdirectory 非 Vue 模板内置属性，放 script 中绑定避免 vue-tsc 误报
const folderInputAttrs = { webkitdirectory: '', directory: '' }

function handleImportCommand(command: string) {
  if (command === 'file') {
    fileInputRef.value?.click()
  } else if (command === 'folder') {
    folderInputRef.value?.click()
  } else if (command === 'webpage') {
    webpageInputVisible.value = true
  }
}

/** 去重收集选中的文件，首次添加时弹出上传设置对话框 */
function addPickedFiles(files: File[]) {
  let added = false
  for (const raw of files) {
    if (pendingFiles.value.some((item) => item.name === raw.name && item.size === raw.size)) continue
    pendingFiles.value.push(raw)
    added = true
  }
  if (added && !uploadDialogVisible.value) {
    syncUploadForm()
    uploadDialogVisible.value = true
  }
}

function onNativeFilesPicked(event: Event) {
  const input = event.target as HTMLInputElement
  addPickedFiles(Array.from(input.files || []))
  input.value = ''
}

// 「解析设置」页签：知识库级全局解析配置，作为全部新入库内容的默认值
const settingsForm = reactive({
  chunk_size: 600,
  chunk_overlap: 80,
  chunk_strategy: 'auto',
  separators: [] as string[],
  parser_engine_rules: [] as OwnKnowledgeParserRule[],
  enable_multimodal: false,
  vlm_model_id: ''
})
const savingSettings = ref(false)

function syncSettingsForm() {
  const kb = activeKb.value
  settingsForm.chunk_size = kb?.chunk_size || meta.value?.chunk_size || 600
  settingsForm.chunk_overlap = kb?.chunk_overlap ?? meta.value?.chunk_overlap ?? 80
  settingsForm.chunk_strategy = kb?.chunk_strategy || meta.value?.chunk_strategy || 'auto'
  settingsForm.parser_engine_rules = (kb?.parser_engine_rules || []).map((rule) => ({
    file_types: [...rule.file_types],
    engine: rule.engine
  }))
  settingsForm.separators = separatorsForForm(kb?.separators)
  settingsForm.enable_multimodal = !!kb?.enable_multimodal
  settingsForm.vlm_model_id = kb?.vlm_model_id || ''
}

async function saveSettings() {
  if (!activeKb.value) return
  if (settingsForm.chunk_size < 100 || settingsForm.chunk_size > 4000) {
    ElMessage.warning('分块大小需在 100 ~ 4000 字之间')
    return
  }
  if (settingsForm.chunk_overlap < 0 || settingsForm.chunk_overlap >= settingsForm.chunk_size) {
    ElMessage.warning('分块重叠需大于等于 0 且小于分块大小')
    return
  }
  if (settingsForm.enable_multimodal && !settingsForm.vlm_model_id) {
    ElMessage.warning('开启图像处理需要选择 VLM 视觉模型')
    return
  }
  savingSettings.value = true
  try {
    await updateOwnKnowledgeBase(activeKb.value.id, {
      name: activeKb.value.name,
      description: activeKb.value.description,
      enabled: activeKb.value.enabled,
      kb_type: activeKb.value.kb_type,
      embedding_model_id: activeKb.value.embedding_model_id,
      chunk_size: settingsForm.chunk_size,
      chunk_overlap: settingsForm.chunk_overlap,
      chunk_strategy: settingsForm.chunk_strategy,
      separators: separatorsToPayload(settingsForm.separators),
      parser_engine_rules: settingsForm.parser_engine_rules,
      enable_multimodal: settingsForm.enable_multimodal,
      vlm_model_id: settingsForm.enable_multimodal ? settingsForm.vlm_model_id : ''
    })
    ElMessage.success('全局解析设置已保存，仅影响新入库的文档与网页')
    await refreshActive()
  } catch (err: any) {
    ElMessage.error(err?.response?.data?.detail || err?.message || '保存失败')
  } finally {
    savingSettings.value = false
  }
}

const qaDialogVisible = ref(false)
const qaEditing = ref<OwnKnowledgeQaPair | null>(null)
const qaSaving = ref(false)
const qaForm = reactive({ question: '', answer: '' })

// ---- 点击文档名打开原格式预览 ----
const docPreviewVisible = ref(false)
const docPreviewDocId = ref('')
const docPreviewName = ref('')

function openDocPreview(row: OwnKnowledgeDocument) {
  if (!row.has_file) {
    ElMessage.warning('该文档未保留原始文件，无法预览；请删除后重新上传')
    return
  }
  docPreviewDocId.value = row.id
  docPreviewName.value = row.title || row.filename
  docPreviewVisible.value = true
}

const activeKb = computed(() => kbList.value.find((kb) => kb.id === activeId.value) || null)
const embeddingModels = computed(() => meta.value?.embedding_models || [])
const hasEmbeddingModels = computed(() => embeddingModels.value.length > 0)
const kbTypeOptions = computed(() =>
  (meta.value?.kb_types || []).map((item) => ({
    ...item,
    icon: item.value === 'qa' ? ChatDotRound : Document
  }))
)
const contentLocked = computed(() => {
  if (!editing.value || !activeKb.value) return false
  const kb = activeKb.value
  return Boolean(kb.document_count || kb.chunk_count || kb.qa_count)
})
const totals = computed(() => ({
  documents: kbList.value.reduce((sum, kb) => sum + (kb.document_count || 0), 0),
  chunks: kbList.value.reduce((sum, kb) => sum + (kb.chunk_count || 0), 0),
  qa: kbList.value.reduce((sum, kb) => sum + (kb.qa_count || 0), 0)
}))
const acceptAttr = computed(() => {
  const exts = [...(meta.value?.extensions || [])]
  // 仅开启多模态的知识库允许直接上传图片
  if (activeKb.value?.enable_multimodal) {
    exts.push(...(meta.value?.image_extensions || []))
  }
  return exts.join(',')
})
const parserEngines = computed(
  () =>
    meta.value?.parser_engines || [
      { value: 'builtin', label: '内置解析', description: '', file_types: [] },
      { value: 'deep', label: '深度解析', description: '', file_types: ['pdf'] }
    ]
)
const parserDefaultEngine = computed(() => meta.value?.parser_engine_default || 'builtin')
// 按文件类型族分组，参考 WeKnora 的解析引擎路由：一个类型族共用一个引擎选择
const PARSER_FILE_GROUPS: { key: string; label: string; extensions: string[] }[] = [
  { key: 'pdf', label: 'PDF 文档', extensions: ['pdf'] },
  { key: 'word', label: 'Word 文档', extensions: ['docx'] },
  { key: 'excel', label: 'Excel 表格', extensions: ['xlsx', 'csv', 'tsv'] },
  { key: 'ppt', label: 'PPT 演示', extensions: ['pptx'] },
  { key: 'markdown', label: 'Markdown', extensions: ['md', 'markdown', 'rst'] },
  { key: 'text', label: '纯文本 / 日志', extensions: ['txt', 'log'] },
  {
    key: 'structured',
    label: '结构化文本',
    extensions: ['json', 'yaml', 'yml', 'xml', 'ini', 'conf']
  },
  { key: 'web', label: '网页', extensions: ['html', 'htm'] },
  { key: 'code', label: '代码文件', extensions: ['py', 'java', 'js', 'ts', 'go', 'sh', 'sql'] }
]
// 文件类型徽标配色，用于解析引擎行的视觉区分
const FILE_GROUP_ACCENTS: Record<string, string> = {
  pdf: '#e5484d',
  word: '#2f6feb',
  excel: '#2e9e5b',
  ppt: '#e07b39',
  markdown: '#7c3aed',
  text: '#64748b',
  structured: '#d97706',
  web: '#0ea5e9',
  code: '#14b8a6'
}

function fileGroupAccent(group: { key: string }) {
  return FILE_GROUP_ACCENTS[group.key] || '#6b7280'
}

function fileGroupBadge(group: { extensions: string[] }) {
  return (group.extensions[0] || 'doc').slice(0, 4).toUpperCase()
}
const parserFileGroups = computed(() => {
  const supported = new Set((meta.value?.extensions || []).map((ext) => ext.replace(/^\./, '')))
  return PARSER_FILE_GROUPS.map((group) => ({
    ...group,
    extensions: group.extensions.filter((ext) => supported.has(ext))
  })).filter((group) => group.extensions.length > 0)
})

function engineOptionsForGroup(group: { extensions: string[] }) {
  return parserEngines.value.filter((item) => {
    const fileTypes = (item.file_types || []).map((ext) => ext.replace(/^\./, ''))
    return !fileTypes.length || fileTypes.some((ext) => group.extensions.includes(ext))
  })
}

function groupEngine(group: { extensions: string[] }) {
  const rule = settingsForm.parser_engine_rules.find((item) =>
    item.file_types.some((ext) => group.extensions.includes(ext.replace(/^\./, '')))
  )
  return rule?.engine || parserDefaultEngine.value
}

/** 选择引擎时写入该类型族的规则；选择默认内置引擎则移除规则，保持「未配置即内置」 */
function setGroupEngine(group: { extensions: string[] }, value: string) {
  const exts = new Set(group.extensions)
  const rest = settingsForm.parser_engine_rules.filter(
    (rule) => !rule.file_types.some((ext) => exts.has(ext.replace(/^\./, '')))
  )
  const engine = String(value || '')
  if (engine && engine !== parserDefaultEngine.value) {
    rest.push({ file_types: [...group.extensions], engine })
  }
  settingsForm.parser_engine_rules = rest
}
const visionModels = computed(() => meta.value?.vision_models || [])
const hasVisionModels = computed(() => visionModels.value.length > 0)
const chunkStrategies = computed(
  () =>
    meta.value?.chunk_strategies || [
      { value: 'auto', label: '自动分块', description: '' },
      { value: 'fixed', label: '固定长度', description: '' }
    ]
)
function optionHint(list: { value: string; description: string }[], value: string) {
  return list.find((item) => item.value === value)?.description || ''
}
const activeEngineLabel = computed(() => {
  const rules = activeKb.value?.parser_engine_rules || []
  if (!rules.length) return engineLabel(parserDefaultEngine.value)
  return rules
    .map(
      (rule) => `${rule.file_types.map((ext) => `.${ext}`).join('/')} → ${engineLabel(rule.engine)}`
    )
    .join('，')
})
// 待上传文件中实际出现的文件类型，逐类选择解析引擎
const uploadFileGroups = computed(() => {
  const exts = new Set(
    pendingFiles.value.map((file) =>
      file.name.includes('.') ? file.name.split('.').pop()!.toLowerCase() : ''
    )
  )
  return parserFileGroups.value
    .map((group) => ({ ...group, extensions: group.extensions.filter((ext) => exts.has(ext)) }))
    .filter((group) => group.extensions.length > 0)
})
const uploadStrategyHint = computed(() =>
  optionHint(chunkStrategies.value, uploadForm.chunk_strategy)
)

function engineLabel(value?: string) {
  return parserEngines.value.find((item) => item.value === value)?.label || '内置解析'
}
function strategyLabel(value?: string) {
  return chunkStrategies.value.find((item) => item.value === value)?.label || value || '自动分块'
}

/** 文档详情展示分隔符：转义换行/制表符；空列表或与系统默认一致时显示为默认 */
function separatorsToText(list: string[] | undefined | null) {
  const values = list || []
  const defaults = meta.value?.separators || []
  if (!values.length) return ''
  if (defaults.length && values.join('\u0001') === defaults.join('\u0001')) return ''
  return values
    .map((item) => item.replace(/\n/g, '\\n').replace(/\t/g, '\\t'))
    .join(',')
}
/** 下拉预选值：知识库未配置时展示系统默认分隔符，便于用户直观看到当前生效的规则 */
function separatorsForForm(list: string[] | undefined | null) {
  if (list?.length) return [...list]
  return [...(meta.value?.separators || [])]
}
/** 提交值：与系统默认一致时回传空数组，沿用知识库的默认配置 */
function separatorsToPayload(list: string[]) {
  const values = list.filter(Boolean)
  const defaults = meta.value?.separators || []
  if (!values.length) return []
  if (defaults.length && values.join('\u0001') === defaults.join('\u0001')) return []
  return values
}

/** 把当前知识库的解析配置预填到上传对话框 */
function syncUploadForm() {
  const kb = activeKb.value
  uploadForm.chunk_size = kb?.chunk_size || meta.value?.chunk_size || 600
  uploadForm.chunk_overlap = kb?.chunk_overlap ?? meta.value?.chunk_overlap ?? 80
  uploadForm.chunk_strategy = kb?.chunk_strategy || meta.value?.chunk_strategy || 'auto'
  for (const key of Object.keys(uploadEngines)) delete uploadEngines[key]
  uploadForm.separators = separatorsForForm(kb?.separators)
  ensureUploadEngines()
}

/** 为待上传文件的每个类型族预选知识库规则引擎，未配置则内置 */
function ensureUploadEngines() {
  for (const group of uploadFileGroups.value) {
    if (!uploadEngines[group.key]) {
      uploadEngines[group.key] = resolveEngineForFile(`sample.${group.extensions[0]}`)
    }
  }
}

/** 取单个待上传文件的解析引擎 */
function engineForUpload(file: File) {
  const ext = file.name.includes('.') ? file.name.split('.').pop()!.toLowerCase() : ''
  const group = uploadFileGroups.value.find((item) => item.extensions.includes(ext))
  return (group && uploadEngines[group.key]) || resolveEngineForFile(file.name)
}

function docSettingTitle(row: OwnKnowledgeDocument) {
  const separators = row.separators?.length
    ? separatorsToText(row.separators) || '系统默认'
    : '系统默认'
  const image = row.image_count ? `；图像描述：${row.image_count} 张` : ''
  return `解析引擎：${engineLabel(row.parser_engine)}；分块策略：${strategyLabel(
    row.chunk_strategy
  )}；分块大小：${row.chunk_size} 字；重叠：${row.chunk_overlap} 字；分隔符：${separators}${image}`
}

/** 对话框内「继续添加」选择文件后并入待上传列表 */
function handleFilePicked(file: UploadFile) {
  if (file.raw) addPickedFiles([file.raw])
}

function removePendingFile(index: number) {
  pendingFiles.value.splice(index, 1)
}

function formatFileSize(size: number) {
  if (size >= 1024 * 1024) return `${(size / 1024 / 1024).toFixed(1)} MB`
  if (size >= 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${size} B`
}

function validateChunkSettings(form: { chunk_size: number; chunk_overlap: number }) {
  if (form.chunk_size < 100 || form.chunk_size > 4000) {
    ElMessage.warning('分块大小需在 100 ~ 4000 字之间')
    return false
  }
  if (form.chunk_overlap < 0 || form.chunk_overlap >= form.chunk_size) {
    ElMessage.warning('分块重叠需大于等于 0 且小于分块大小')
    return false
  }
  return true
}

/** 按对话框中的解析设置逐个上传文件 */
async function confirmUpload() {
  if (!activeKb.value || !pendingFiles.value.length) return
  if (!validateChunkSettings(uploadForm)) return
  uploading.value = true
  const failures: string[] = []
  let success = 0
  try {
    for (const file of [...pendingFiles.value]) {
      try {
        await uploadOwnKnowledgeDocument(activeKb.value.id, file, {
          chunkSize: uploadForm.chunk_size,
          chunkOverlap: uploadForm.chunk_overlap,
          chunkStrategy: uploadForm.chunk_strategy,
          separators: separatorsToPayload(uploadForm.separators),
          parserEngine: engineForUpload(file)
        })
        success += 1
      } catch (err: any) {
        failures.push(`${file.name}：${err?.response?.data?.detail || '上传失败'}`)
      }
    }
    if (failures.length) {
      ElMessage.error(failures.join('；'))
    } else {
      ElMessage.success(`已上传 ${success} 个文档并完成解析入库`)
    }
    await Promise.all([loadDocuments(), refreshActive()])
    uploadDialogVisible.value = false
  } finally {
    uploading.value = false
  }
}

// ---- 重建知识（参考 WeKnora「重新解析」）：预填该文档上次解析配置，可调整后重建切片与向量 ----
const reparseDialogVisible = ref(false)
const reparseDoc = ref<OwnKnowledgeDocument | null>(null)
// 历史入库文档未保留原文：弹窗内提示无法重建
const reparseLegacy = ref(false)
const reparsing = ref(false)
const reparseForm = reactive({
  chunk_size: 600,
  chunk_overlap: 80,
  chunk_strategy: 'auto',
  separators: [] as string[],
  parser_engine: ''
})
const reparseDocGroup = computed(() => {
  const filename = reparseDoc.value?.filename || ''
  const ext = filename.includes('.') ? filename.split('.').pop()!.toLowerCase() : ''
  const matched = parserFileGroups.value.find((group) => group.extensions.includes(ext))
  if (matched) return matched
  return {
    key: ext || 'document',
    label: ext ? `${ext.toUpperCase()} 文档` : '文档',
    extensions: ext ? [ext] : []
  }
})
const reparseEngineOptions = computed(() => {
  const group = reparseDocGroup.value
  if (!group.extensions.length) return parserEngines.value
  return engineOptionsForGroup(group)
})

/** 按文件扩展名匹配知识库解析规则；未配置的类型回退内置解析 */
function resolveEngineForFile(filename: string) {
  const ext = filename.includes('.') ? filename.split('.').pop()!.toLowerCase() : ''
  const rule = (activeKb.value?.parser_engine_rules || []).find((item) =>
    item.file_types.some((type) => type.replace(/^\./, '') === ext)
  )
  return rule?.engine || parserDefaultEngine.value
}
const reparseStrategyHint = computed(() =>
  optionHint(chunkStrategies.value, reparseForm.chunk_strategy)
)

watch(reparseDialogVisible, (visible) => {
  if (!visible) {
    reparseDoc.value = null
    reparseLegacy.value = false
    reparsing.value = false
  }
})

/** 打开重建弹窗：预填该文档上次解析时的配置 */
function openReparse(row: OwnKnowledgeDocument) {
  if (!row.has_file) {
    reparseDoc.value = null
    reparseLegacy.value = true
    reparseDialogVisible.value = true
    return
  }
  reparseDoc.value = row
  reparseForm.chunk_size = row.chunk_size || activeKb.value?.chunk_size || meta.value?.chunk_size || 600
  reparseForm.chunk_overlap =
    row.chunk_overlap ?? activeKb.value?.chunk_overlap ?? meta.value?.chunk_overlap ?? 80
  reparseForm.chunk_strategy = row.chunk_strategy || 'auto'
  reparseForm.parser_engine = resolveEngineForFile(row.filename || '')
  reparseForm.separators = separatorsForForm(row.separators)
  reparseDialogVisible.value = true
}

/** 确认重建：后端立即置「解析中」并在后台解析，前端轮询直到状态结束 */
async function confirmReparse() {
  if (!reparseDoc.value) return
  if (!validateChunkSettings(reparseForm)) return
  reparsing.value = true
  try {
    await reparseOwnKnowledgeDocument(reparseDoc.value.id, {
      chunkSize: reparseForm.chunk_size,
      chunkOverlap: reparseForm.chunk_overlap,
      chunkStrategy: reparseForm.chunk_strategy,
      separators: separatorsToPayload(reparseForm.separators),
      parserEngine: reparseForm.parser_engine
    })
    ElMessage.success('已开始重建知识，解析完成后切片将自动更新')
    reparseDialogVisible.value = false
    await loadDocuments()
    scheduleParsingPoll()
  } catch (err: any) {
    ElMessage.error(err?.response?.data?.detail || '重建失败，请稍后重试')
  } finally {
    reparsing.value = false
  }
}

// 重建为后台解析：有文档处于「解析中」时每 2 秒刷新一次列表
let parsingPollTimer: number | null = null

function scheduleParsingPoll() {
  if (parsingPollTimer !== null) return
  parsingPollTimer = window.setTimeout(async () => {
    parsingPollTimer = null
    if (!documents.value.some((d) => d.status === 'parsing')) return
    await loadDocuments()
    if (documents.value.some((d) => d.status === 'parsing')) scheduleParsingPoll()
  }, 2000)
}
const vectorSummary = computed(() => {
  const kb = activeKb.value
  if (!kb) return ''
  if (!kb.embedding_model) return '未启用向量检索 · 关键词检索'
  return `向量模型 ${kb.embedding_model}${kb.has_vector ? '' : ' · 向量库未连接'}`
})

const tabs = computed(() => {
  const base: { key: PanelTab; label: string; icon: Component; count?: number }[] =
    activeKb.value?.kb_type === 'qa'
      ? [
          { key: 'qa', label: '问答管理', icon: ChatDotRound, count: qaPairs.value.length },
          { key: 'search', label: '检索测试', icon: Search }
        ]
      : [
          { key: 'docs', label: '文档管理', icon: Files, count: documents.value.length },
          { key: 'upload', label: '上传文档', icon: UploadFilled },
          { key: 'search', label: '检索测试', icon: Search },
          { key: 'settings', label: '解析设置', icon: Setting }
        ]
  return base
})

onMounted(async () => {
  await loadAll()
})

async function loadAll() {
  loading.value = true
  try {
    const [listRes, metaRes] = await Promise.all([listOwnKnowledgeBases(), getOwnKnowledgeMeta()])
    kbList.value = listRes.data.knowledge_bases
    meta.value = metaRes.data
    if (!kbList.value.some((kb) => kb.id === activeId.value)) {
      activeId.value = ''
    }
    if (activeId.value) {
      searchScopes.value = [activeId.value]
      ensureTab()
      await loadActiveData()
    } else {
      documents.value = []
      qaPairs.value = []
    }
  } catch {
    /* 错误已由请求拦截器提示 */
  } finally {
    loading.value = false
  }
}

function ensureTab() {
  if (!tabs.value.some((tab) => tab.key === activeTab.value)) {
    activeTab.value = activeKb.value?.kb_type === 'qa' ? 'qa' : 'docs'
  }
}

async function selectKb(id: string) {
  if (activeId.value === id) return
  activeId.value = id
  searchScopes.value = [id]
  searchResult.value = null
  ensureTab()
  await loadActiveData()
}

function backToList() {
  activeId.value = ''
  documents.value = []
  qaPairs.value = []
  searchResult.value = null
  activeTab.value = 'docs'
}

async function loadActiveData() {
  if (!activeId.value) return
  syncUploadForm()
  syncSettingsForm()
  if (activeKb.value?.kb_type === 'qa') {
    documents.value = []
    await loadQaPairs()
  } else {
    qaPairs.value = []
    await loadDocuments()
  }
}

async function loadDocuments() {
  if (!activeId.value) return
  try {
    const res = await listOwnKnowledgeDocuments(activeId.value)
    documents.value = res.data.documents
  } catch {
    documents.value = []
  }
  // 有文档正在后台解析（重建/上传）时持续轮询刷新状态
  if (documents.value.some((d) => d.status === 'parsing')) scheduleParsingPoll()
}

async function loadQaPairs() {
  if (!activeId.value) return
  try {
    const res = await listOwnKnowledgeQaPairs(activeId.value)
    qaPairs.value = res.data.qa_pairs
  } catch {
    qaPairs.value = []
  }
}

async function refreshActive() {
  try {
    const res = await listOwnKnowledgeBases()
    kbList.value = res.data.knowledge_bases
  } catch {
    /* 忽略刷新失败 */
  }
}

function defaultEmbeddingId() {
  return embeddingModels.value[0]?.id || ''
}

function openCreate() {
  editing.value = false
  dialogForm.name = ''
  dialogForm.description = ''
  dialogForm.enabled = true
  dialogForm.kb_type = 'document'
  dialogForm.embedding_model_id = defaultEmbeddingId()
  dialogForm.chunk_size = meta.value?.chunk_size || 600
  dialogForm.chunk_overlap = meta.value?.chunk_overlap ?? 80
  dialogForm.chunk_strategy = meta.value?.chunk_strategy || 'auto'
  dialogForm.separators = separatorsForForm(meta.value?.separators)
  dialogForm.enable_multimodal = false
  dialogForm.vlm_model_id = ''
  dialogVisible.value = true
}

function openEdit() {
  if (!activeKb.value) return
  editing.value = true
  dialogForm.name = activeKb.value.name
  dialogForm.description = activeKb.value.description
  dialogForm.enabled = activeKb.value.enabled
  dialogForm.kb_type = activeKb.value.kb_type || 'document'
  dialogForm.embedding_model_id = activeKb.value.embedding_model_id || ''
  dialogForm.chunk_size = activeKb.value.chunk_size || 600
  dialogForm.chunk_overlap = activeKb.value.chunk_overlap ?? 80
  dialogForm.chunk_strategy = activeKb.value.chunk_strategy || 'auto'
  dialogForm.separators = separatorsForForm(activeKb.value.separators)
  dialogForm.enable_multimodal = !!activeKb.value.enable_multimodal
  dialogForm.vlm_model_id = activeKb.value.vlm_model_id || ''
  dialogVisible.value = true
}

async function submitDialog() {
  const name = dialogForm.name.trim()
  if (!name) {
    ElMessage.warning('请填写知识库名称')
    return
  }
  if (hasEmbeddingModels.value && !dialogForm.embedding_model_id && !contentLocked.value) {
    ElMessage.warning('请选择 Embedding 嵌入模型，否则只能做关键词检索')
    return
  }
  if (
    dialogForm.chunk_size < 100 ||
    dialogForm.chunk_size > 4000 ||
    dialogForm.chunk_overlap < 0 ||
    dialogForm.chunk_overlap >= dialogForm.chunk_size
  ) {
    ElMessage.warning('分块大小需在 100 ~ 4000 字之间，且重叠必须小于分块大小')
    return
  }
  if (dialogForm.enable_multimodal && !dialogForm.vlm_model_id) {
    ElMessage.warning('开启多模态需要选择 VLM 视觉模型')
    return
  }
  dialogSaving.value = true
  try {
    const payload = {
      name,
      description: dialogForm.description,
      enabled: dialogForm.enabled,
      kb_type: dialogForm.kb_type,
      embedding_model_id: dialogForm.embedding_model_id,
      chunk_size: dialogForm.chunk_size,
      chunk_overlap: dialogForm.chunk_overlap,
      chunk_strategy: dialogForm.chunk_strategy,
      separators: separatorsToPayload(dialogForm.separators),
      parser_engine_rules: editing.value ? activeKb.value?.parser_engine_rules || [] : [],
      enable_multimodal: dialogForm.enable_multimodal,
      vlm_model_id: dialogForm.enable_multimodal ? dialogForm.vlm_model_id : ''
    }
    if (editing.value && activeKb.value) {
      await updateOwnKnowledgeBase(activeKb.value.id, payload)
      ElMessage.success('知识库已更新')
    } else {
      const res = await createOwnKnowledgeBase(payload)
      activeId.value = res.data.id
      searchScopes.value = [res.data.id]
      activeTab.value = res.data.kb_type === 'qa' ? 'qa' : 'docs'
      ElMessage.success(
        res.data.kb_type === 'qa' ? '问答知识库已创建，可以添加问答对了' : '知识库已创建，可以上传文档了'
      )
    }
    dialogVisible.value = false
    await loadAll()
  } catch (err: any) {
    ElMessage.error(err?.response?.data?.detail || err?.message || '保存失败')
  } finally {
    dialogSaving.value = false
  }
}

async function onToggleEnabled() {
  if (!activeKb.value) return
  try {
    await updateOwnKnowledgeBase(activeKb.value.id, {
      name: activeKb.value.name,
      description: activeKb.value.description,
      enabled: activeKb.value.enabled,
      kb_type: activeKb.value.kb_type,
      embedding_model_id: activeKb.value.embedding_model_id,
      chunk_size: activeKb.value.chunk_size,
      chunk_overlap: activeKb.value.chunk_overlap,
      chunk_strategy: activeKb.value.chunk_strategy,
      separators: activeKb.value.separators,
      parser_engine_rules: activeKb.value.parser_engine_rules || [],
      enable_multimodal: !!activeKb.value.enable_multimodal,
      vlm_model_id: activeKb.value.vlm_model_id || ''
    })
    ElMessage.success(activeKb.value.enabled ? '已启用，Agent 可检索' : '已停用')
  } catch {
    activeKb.value.enabled = !activeKb.value.enabled
  }
}

async function removeKb() {
  if (!activeKb.value) return
  try {
    await ElMessageBox.confirm(
      `删除「${activeKb.value.name}」会同时删除其全部内容与向量索引，确认继续？`,
      '删除知识库',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  try {
    await deleteOwnKnowledgeBase(activeKb.value.id)
    ElMessage.success('知识库已删除')
    activeId.value = ''
    searchResult.value = null
    await loadAll()
  } catch (err: any) {
    ElMessage.error(err?.response?.data?.detail || '删除失败')
  }
}

/** 导入网页：抓取正文后按知识库默认分块设置切片入库（参考 WeKnora 的网页导入） */
async function importWebpage() {
  if (!activeKb.value) return
  const url = webpageUrl.value.trim()
  if (!url) {
    ElMessage.warning('请输入要导入的网页地址')
    return
  }
  if (!/^https?:\/\//i.test(url)) {
    ElMessage.warning('网页地址需以 http:// 或 https:// 开头')
    return
  }
  importingWebpage.value = true
  try {
    const res = await importOwnKnowledgeWebpage(activeKb.value.id, { url })
    const suffix =
      res.data.vector_status === 'indexed'
        ? '已写入向量库'
        : res.data.vector_status === 'failed'
          ? '向量化失败，已退回关键词检索'
          : '未启用向量索引，使用关键词检索'
    ElMessage.success(`《${res.data.title}》已入库，切分为 ${res.data.chunk_count} 段 · ${suffix}`)
    webpageUrl.value = ''
    await Promise.all([loadDocuments(), refreshActive()])
  } catch (err: any) {
    ElMessage.error(err?.response?.data?.detail || '网页导入失败')
  } finally {
    importingWebpage.value = false
  }
}

async function removeDoc(row: OwnKnowledgeDocument) {
  try {
    await ElMessageBox.confirm(`确认删除文档「${row.title || row.filename}」？`, '删除文档', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消'
    })
  } catch {
    return
  }
  try {
    await deleteOwnKnowledgeDocument(row.id)
    ElMessage.success('文档已删除')
    await Promise.all([loadDocuments(), refreshActive()])
  } catch (err: any) {
    ElMessage.error(err?.response?.data?.detail || '删除失败')
  }
}

function openQaDialog(row?: OwnKnowledgeQaPair) {
  qaEditing.value = row || null
  qaForm.question = row?.question || ''
  qaForm.answer = row?.answer || ''
  qaDialogVisible.value = true
}

async function submitQa() {
  const questionText = qaForm.question.trim()
  const answerText = qaForm.answer.trim()
  if (!questionText || !answerText) {
    ElMessage.warning('请填写问题与答案')
    return
  }
  qaSaving.value = true
  try {
    if (qaEditing.value) {
      await updateOwnKnowledgeQaPair(qaEditing.value.id, {
        question: questionText,
        answer: answerText
      })
      ElMessage.success('问答对已更新')
    } else if (activeId.value) {
      await createOwnKnowledgeQaPair(activeId.value, {
        question: questionText,
        answer: answerText
      })
      ElMessage.success('问答对已添加')
    }
    qaDialogVisible.value = false
    await Promise.all([loadQaPairs(), refreshActive()])
  } catch (err: any) {
    ElMessage.error(err?.response?.data?.detail || err?.message || '保存失败')
  } finally {
    qaSaving.value = false
  }
}

async function removeQa(row: OwnKnowledgeQaPair) {
  try {
    await ElMessageBox.confirm(`确认删除问答「${row.question}」？`, '删除问答', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消'
    })
  } catch {
    return
  }
  try {
    await deleteOwnKnowledgeQaPair(row.id)
    ElMessage.success('问答对已删除')
    await Promise.all([loadQaPairs(), refreshActive()])
  } catch (err: any) {
    ElMessage.error(err?.response?.data?.detail || '删除失败')
  }
}

async function onSearch() {
  const text = question.value.trim()
  if (!text) {
    ElMessage.warning('请输入要检索的问题')
    return
  }
  searching.value = true
  try {
    const res = await searchOwnKnowledge(text, searchScopes.value, 5)
    searchResult.value = res.data
  } catch {
    searchResult.value = null
  } finally {
    searching.value = false
  }
}

function vectorTagType(status: string) {
  if (status === 'indexed') return 'success'
  if (status === 'failed') return 'danger'
  return 'info'
}

function vectorTagText(status: string) {
  if (status === 'indexed') return '已向量化'
  if (status === 'failed') return '向量失败'
  return '未向量化'
}

function searchModeText(mode: string) {
  if (mode === 'vector') return '向量检索'
  if (mode === 'hybrid') return '混合检索'
  return '关键词检索'
}

function formatSize(bytes: number) {
  if (!bytes) return '-'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

function formatTime(value?: string | null) {
  if (!value) return '-'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '-'
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}
</script>

<style scoped lang="scss">
.own-panel {
  display: flex;
  flex-direction: column;
  gap: 18px;
  padding: 4px 2px 12px;
}

.panel-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.stat-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.stat-chip {
  padding: 4px 12px;
  font-size: 12px;
  color: var(--app-text-3);
  background: var(--app-surface-soft);
  border-radius: 999px;

  b {
    margin-right: 3px;
    font-size: 13px;
    color: var(--app-text-1);
  }
}

.vector-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 11px;
  font-size: 11.5px;
  border-radius: 999px;

  &.on {
    color: #047857;
    background: rgb(16 185 129 / 12%);
  }

  &.off {
    color: #b45309;
    background: rgb(245 158 11 / 14%);
  }
}

.vector-dot {
  width: 6px;
  height: 6px;
  background: currentcolor;
  border-radius: 50%;
}

.stat-tip {
  font-size: 11.5px;
  color: var(--app-text-3);
}

.panel-actions {
  display: flex;
  align-items: center;
  gap: 10px;
}

.kb-gallery {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(270px, 1fr));
  gap: 14px;
}

.kb-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 16px;
  text-align: left;
  cursor: pointer;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius);
  transition: border-color 0.18s, box-shadow 0.18s, transform 0.18s;

  &:hover {
    border-color: var(--app-border-strong);
    box-shadow: 0 8px 24px rgb(15 23 42 / 8%);
    transform: translateY(-1px);
  }
}

.kb-card-head {
  display: flex;
  align-items: flex-start;
  gap: 10px;
}

.kb-card-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: 0 0 34px;
  width: 34px;
  height: 34px;
  color: #2f6feb;
  background: color-mix(in srgb, #2f6feb 12%, transparent);
  border-radius: 9px;

  &.qa {
    color: #b45309;
    background: rgb(245 158 11 / 14%);
  }
}

.kb-card-title {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 4px;
  min-width: 0;

  strong {
    overflow: hidden;
    font-size: 14px;
    line-height: 1.4;
    color: var(--app-text-1);
    white-space: nowrap;
    text-overflow: ellipsis;
  }

  .kb-type {
    align-self: flex-start;
  }
}

.kb-type {
  flex-shrink: 0;
  padding: 1px 7px;
  font-size: 10.5px;
  color: #475569;
  background: rgb(148 163 184 / 18%);
  border-radius: 999px;

  &.qa {
    color: #b45309;
    background: rgb(245 158 11 / 16%);
  }
}

.kb-state {
  flex-shrink: 0;
  width: 6px;
  height: 6px;
  margin-top: 7px;
  background: #22c55e;
  border-radius: 50%;

  &.off {
    background: #cbd5e1;
  }
}

.kb-card-desc {
  display: -webkit-box;
  min-height: 37px;
  margin: 0;
  overflow: hidden;
  font-size: 11.5px;
  line-height: 1.6;
  color: var(--app-text-3);
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}

.kb-card-stats {
  display: flex;
  gap: 8px;
}

.kb-stat {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
  padding: 8px 10px;
  background: var(--app-surface-soft);
  border-radius: 8px;

  b {
    overflow: hidden;
    font-size: 13px;
    font-weight: 600;
    color: var(--app-text-1);
    white-space: nowrap;
    text-overflow: ellipsis;
  }

  span {
    font-size: 10.5px;
    color: var(--app-text-3);
  }
}

.kb-card-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-top: auto;
  padding-top: 2px;
}

.kb-card-model {
  min-width: 0;
  overflow: hidden;
  font-size: 11px;
  color: var(--app-text-3);
  white-space: nowrap;
  text-overflow: ellipsis;
}

.kb-card-enter {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  gap: 3px;
  font-size: 11.5px;
  color: var(--el-color-primary);
}

.kb-card-add {
  align-items: center;
  justify-content: center;
  gap: 6px;
  min-height: 208px;
  color: var(--app-text-3);
  text-align: center;
  background: transparent;
  border-style: dashed;

  strong {
    font-size: 13px;
    color: var(--app-text-2);
  }

  > span:last-child {
    font-size: 11.5px;
  }

  &:hover {
    color: var(--el-color-primary);
    border-color: var(--el-color-primary);

    strong {
      color: var(--el-color-primary);
    }
  }
}

.kb-add-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 40px;
  height: 40px;
  margin-bottom: 2px;
  color: var(--el-color-primary);
  background: color-mix(in srgb, var(--el-color-primary) 10%, transparent);
  border-radius: 12px;
}

.kb-workspace {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}

.ws-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 18px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius);
}

.ws-title {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 9px;

  strong {
    font-size: 14px;
    color: var(--app-text-1);
  }
}

.ws-back {
  gap: 3px;
  padding: 0;
  font-size: 12px;
  color: var(--app-text-3);

  &:hover {
    color: var(--el-color-primary);
  }
}

.ws-divider {
  width: 1px;
  height: 14px;
  background: var(--app-border-strong);
}

.ws-meta {
  font-size: 11.5px;
  color: var(--app-text-3);
}

.ws-actions {
  display: flex;
  align-items: center;
  gap: 10px;
}

.ws-tabs {
  display: flex;
  gap: 8px;
  padding: 5px;
  background: var(--app-surface-soft);
  border-radius: var(--app-radius);
}

.ws-tab {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 9px 18px;
  font-size: 13px;
  color: var(--app-text-2);
  cursor: pointer;
  background: transparent;
  border: none;
  border-radius: var(--app-radius-sm);
  transition: background-color 0.18s, color 0.18s, box-shadow 0.18s;

  b {
    padding: 0 6px;
    font-size: 11px;
    font-weight: 600;
    color: var(--app-text-3);
    background: var(--app-surface);
    border-radius: 999px;
  }

  &:hover {
    color: var(--app-text-1);
  }

  &.active {
    color: var(--app-primary);
    background: var(--app-surface);
    box-shadow: 0 2px 8px rgb(15 23 42 / 6%);

    b {
      color: var(--app-primary);
      background: var(--app-primary-soft);
    }
  }
}

.ws-panel {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.ws-card {
  padding: 20px 22px;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius);
}

.ws-card-title {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 10px;
  margin-bottom: 16px;

  strong {
    font-size: 13.5px;
    color: var(--app-text-1);
  }

  span {
    font-size: 11.5px;
    line-height: 1.6;
    color: var(--app-text-3);
  }
}

.qa-add {
  margin-left: auto;
}

/* ---- 添加文档下拉入口 ---- */
.add-doc-dropdown {
  margin-left: auto;
}

.add-doc-caret {
  margin-left: 4px;
}

.hidden-file-input {
  display: none;
}

.format-block {
  margin-top: 20px;
}

.format-title {
  margin-bottom: 8px;
  font-size: 12px;
  font-weight: 600;
  color: var(--app-text-2);
}

.format-list {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
}

.format-chip {
  padding: 2px 9px;
  font-size: 11px;
  color: var(--app-text-3);
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 5px;
}

.upload-notes {
  padding: 14px 18px 14px 32px;
  margin: 20px 0 0;
  font-size: 11.5px;
  line-height: 1.9;
  color: var(--app-text-3);
  background: var(--app-surface-soft);
  border-radius: var(--app-radius-sm);

  .multimodal-on {
    color: #047857;
  }
}

/* ---- 网页导入 ---- */
.webpage-form {
  display: flex;
  gap: 10px;
  margin-top: 16px;

  .webpage-input {
    flex: 1;
  }
}

.webpage-notes {
  margin-top: 14px;
}

/* ---- 多模态图像处理 ---- */
.multimodal-box {
  width: 100%;
}

.multimodal-head {
  display: flex;
  align-items: center;
  gap: 10px;
}

.multimodal-label {
  font-size: 12px;
  color: var(--app-text-2);
  white-space: nowrap;
}

.multimodal-select {
  flex: 1;
  min-width: 0;
}

/* ---- 全局解析设置页签 ---- */
.ws-card.parser-settings-card {
  padding: 0;
  overflow: hidden;
}

.settings-page-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  padding: 18px 22px;
  background: linear-gradient(180deg, var(--app-surface-soft), var(--app-surface));
  border-bottom: 1px solid var(--app-border);
}

.settings-page-title {
  display: flex;
  flex-direction: column;
  gap: 4px;

  strong {
    font-size: 15px;
    font-weight: 600;
    color: var(--app-text-1);
  }

  span {
    font-size: 12px;
    line-height: 1.5;
    color: var(--app-text-3);
  }
}

.settings-scope-tag {
  flex-shrink: 0;
  padding: 4px 10px;
  font-size: 11px;
  line-height: 1.4;
  color: var(--el-color-primary);
  background: color-mix(in srgb, var(--el-color-primary) 10%, transparent);
  border: 1px solid color-mix(in srgb, var(--el-color-primary) 22%, transparent);
  border-radius: 999px;
}

.settings-section {
  padding: 18px 22px;
  border-bottom: 1px solid var(--app-border);
}

.settings-section-head {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  margin-bottom: 14px;

  > div strong {
    display: block;
    font-size: 13.5px;
    font-weight: 600;
    line-height: 1.4;
    color: var(--app-text-1);
  }

  > div span {
    display: block;
    margin-top: 2px;
    font-size: 11.5px;
    line-height: 1.5;
    color: var(--app-text-3);
  }
}

.settings-section-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: 0 0 30px;
  width: 30px;
  height: 30px;
  margin-top: 1px;
  font-size: 15px;
  color: var(--el-color-primary);
  background: color-mix(in srgb, var(--el-color-primary) 12%, transparent);
  border-radius: 8px;
}

.settings-section .parser-routing {
  margin-bottom: 0;
}

.settings-panel-grid {
  grid-template-columns: repeat(3, minmax(0, 1fr));
  margin-top: 0;
}

.settings-panel-grid .setting-field {
  padding: 12px 14px;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 10px;
}

.settings-panel-grid .setting-field .field-label {
  font-size: 12.5px;
  font-weight: 500;
  color: var(--app-text-1);
}

.settings-multimodal {
  padding: 12px 14px;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 10px;
}

.settings-section .settings-multimodal {
  margin-top: 0;
}

.multimodal-toggle {
  display: flex;
  flex: 1;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.multimodal-copy {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;

  strong {
    font-size: 12.5px;
    font-weight: 500;
    color: var(--app-text-1);
  }

  span {
    font-size: 11px;
    line-height: 1.4;
    color: var(--app-text-3);
  }
}

.settings-multimodal .multimodal-head {
  flex-wrap: wrap;
  gap: 12px;
}

.settings-multimodal .multimodal-select {
  flex: 0 1 260px;
}

.settings-tip {
  display: flex;
  gap: 10px;
  padding: 12px 14px;
  margin: 16px 22px 0;
  font-size: 11.5px;
  line-height: 1.7;
  color: var(--app-text-2);
  background: color-mix(in srgb, var(--el-color-primary) 5%, transparent);
  border: 1px solid color-mix(in srgb, var(--el-color-primary) 16%, transparent);
  border-radius: 10px;

  .el-icon {
    flex-shrink: 0;
    margin-top: 2px;
    color: var(--el-color-primary);
  }

  p {
    margin: 0;
  }

  p + p {
    margin-top: 3px;
  }
}

.settings-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 12px;
  padding: 14px 22px;
  margin-top: 16px;
  background: var(--app-surface-soft);
  border-top: 1px solid var(--app-border);
}

.settings-actions-hint {
  margin-right: auto;
  font-size: 11.5px;
  color: var(--app-text-3);
}

@media (max-width: 900px) {
  .settings-panel-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 640px) {
  .settings-page-head,
  .settings-section {
    padding: 16px;
  }

  .settings-tip {
    margin: 14px 16px 0;
  }

  .settings-actions {
    padding: 14px 16px;
  }

  .settings-panel-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}

/* ---- 上传文档设置对话框 ---- */
/* append-to-body 后对话框元素不在组件作用域内，需用全局选择器 */
:global(.upload-dialog.el-dialog) {
  min-height: 600px;
}

.upload-file-block {
  margin-bottom: 16px;
}

.upload-file-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;

  strong {
    font-size: 13px;
    color: var(--app-text-1);
  }
}

.upload-file-list {
  padding: 8px 12px;
  margin: 0;
  font-size: 12px;
  list-style: none;
  color: var(--app-text-2);
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-sm);

  li {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 4px 0;

    .el-icon {
      color: var(--app-text-3);
    }
  }

  .upload-file-name {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  small {
    color: var(--app-text-3);
  }
}

.reparse-warn {
  margin-bottom: 14px;
}

.upload-dialog-settings-title {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 12px;

  strong {
    font-size: 13px;
    color: var(--app-text-1);
  }

  span {
    font-size: 11.5px;
    color: var(--app-text-3);
  }
}

.setting-hint.warn {
  color: var(--el-color-warning);
}

.settings-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px 16px;
}

.setting-field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
}

.setting-wide {
  grid-column: 1 / -1;
}

.setting-field .field-label {
  font-size: 12px;
  color: var(--app-text-2);
}

.setting-number {
  width: 100%;
}

.setting-hint {
  font-size: 11px;
  line-height: 1.5;
  color: var(--app-text-3);
}

.parser-routing {
  margin-bottom: 12px;
  overflow: hidden;
  border: 1px solid var(--app-border);
  border-radius: 10px;
  background: var(--app-surface-soft);
}

.parser-routing-head {
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 11px 16px 10px;
  border-bottom: 1px solid var(--app-border);
}

.parser-routing-head .field-label {
  font-size: 13px;
  font-weight: 600;
  color: var(--app-text-1);
}

.parser-routing-list {
  display: flex;
  flex-direction: column;
}

.parser-routing-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 9px 16px;
  transition: background-color 0.15s ease;
}

.parser-routing-row::before {
  content: attr(data-ext);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: 0 0 38px;
  width: 38px;
  height: 38px;
  border-radius: 9px;
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.02em;
  color: var(--parser-accent, #6b7280);
  background: color-mix(in srgb, var(--parser-accent, #6b7280) 13%, transparent);
}

.parser-routing-row:hover {
  background: color-mix(in srgb, var(--parser-accent, #6b7280) 5%, transparent);
}

.parser-routing-row + .parser-routing-row {
  border-top: 1px solid var(--app-border);
}

.parser-routing-meta {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.parser-routing-meta strong {
  font-size: 13px;
  font-weight: 500;
  line-height: 1.3;
  color: var(--app-text-1);
}

.parser-routing-meta span {
  font-size: 11px;
  line-height: 1.3;
  color: var(--app-text-3);
}

.parser-routing-select {
  width: 190px;
  flex-shrink: 0;
}

@media (max-width: 720px) {
  .parser-routing-row {
    flex-wrap: wrap;
  }

  .parser-routing-select {
    width: 100%;
  }
}

.doc-setting {
  display: flex;
  flex-direction: column;
  gap: 2px;
  line-height: 1.4;
}

.doc-engine {
  font-size: 12px;
  color: var(--app-text-1);
}

.doc-chunk {
  font-size: 11px;
  color: var(--app-text-3);
}

.dialog-grid {
  width: 100%;
}

@media (max-width: 720px) {
  .settings-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}

.search-form {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.search-field {
  display: flex;
  flex-direction: column;
  gap: 7px;
}

.field-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--app-text-2);
}

.scope-select {
  width: 100%;
}

.search-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  padding-top: 4px;
}

.search-hint {
  font-size: 11.5px;
  color: var(--app-text-3);
}

.mode-tag {
  margin-left: auto;
}

.ws-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 46px 20px;
  color: var(--app-text-3);
  background: var(--app-surface-soft);
  border-radius: var(--app-radius-sm);

  strong {
    font-size: 13px;
    color: var(--app-text-2);
  }

  span {
    font-size: 11.5px;
    line-height: 1.6;
    text-align: center;
  }

  .el-button {
    margin-top: 6px;
  }
}

.hit-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.hit {
  padding: 16px 18px;
  background: var(--app-surface-soft);
  border: 1px solid transparent;
  border-radius: var(--app-radius-sm);
  transition: border-color 0.18s;

  &:hover {
    border-color: var(--app-border);
  }
}

.hit-head {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 11.5px;
  color: var(--app-text-3);
}

.hit-index {
  font-weight: 600;
  color: var(--app-primary);
}

.hit-source {
  flex: 1;
  overflow: hidden;
  font-size: 12.5px;
  font-weight: 600;
  color: var(--app-text-2);
  white-space: nowrap;
  text-overflow: ellipsis;
}

.hit-kind {
  padding: 1px 8px;
  color: #b45309;
  background: rgb(245 158 11 / 14%);
  border-radius: 999px;
}

.hit-retrieval {
  padding: 1px 8px;
  color: var(--app-text-3);
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 999px;
}

.hit-score {
  padding: 2px 9px;
  font-weight: 600;
  color: var(--app-primary);
  background: var(--app-primary-soft);
  border-radius: 999px;
}

.score-bar {
  height: 4px;
  margin: 10px 0 12px;
  overflow: hidden;
  background: rgb(148 163 184 / 30%);
  border-radius: 999px;

  i {
    display: block;
    height: 100%;
    background: linear-gradient(90deg, var(--app-primary), #7c5cfc);
    border-radius: 999px;
    transition: width 0.3s ease;
  }
}

.hit-question {
  margin-bottom: 6px;
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1.7;
  color: var(--app-text-1);
}

.hit-content {
  display: -webkit-box;
  margin: 0;
  overflow: hidden;
  font-size: 12.5px;
  line-height: 1.8;
  color: var(--app-text-2);
  white-space: pre-wrap;
  -webkit-line-clamp: 8;
  -webkit-box-orient: vertical;
}

.hit-terms {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 10px;
}

.term {
  padding: 1px 7px;
  font-size: 10.5px;
  color: var(--app-text-3);
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: 5px;
}

.doc-name {
  display: flex;
  align-items: center;
  gap: 8px;
}

.doc-name-clickable {
  cursor: pointer;

  &:hover {
    .doc-name-text strong {
      color: var(--app-primary);
      text-decoration: underline;
    }
  }
}

.doc-name-text {
  display: flex;
  flex-direction: column;
  min-width: 0;

  strong {
    overflow: hidden;
    font-size: 12.5px;
    color: var(--app-text-1);
    white-space: nowrap;
    text-overflow: ellipsis;
  }

  small {
    font-size: 11px;
    color: var(--app-text-3);
  }
}

.doc-table {
  :deep(.el-table__cell) {
    padding: 11px 0;
  }
}

.qa-question {
  font-size: 12.5px;
  font-weight: 600;
  line-height: 1.7;
  color: var(--app-text-1);
}

.qa-answer {
  display: -webkit-box;
  overflow: hidden;
  font-size: 12.5px;
  line-height: 1.7;
  color: var(--app-text-2);
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}

.type-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  width: 100%;
}

.type-card {
  display: flex;
  align-items: flex-start;
  gap: 11px;
  padding: 14px 15px;
  text-align: left;
  cursor: pointer;
  background: var(--app-surface);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-sm);
  transition: border-color 0.18s, background-color 0.18s;

  &:hover:not(:disabled) {
    border-color: var(--app-border-strong);
  }

  &.active {
    background: var(--app-primary-soft);
    border-color: var(--app-primary);
  }

  &.locked {
    cursor: not-allowed;
    opacity: 0.72;
  }
}

.type-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  color: var(--app-primary);
  background: var(--app-primary-soft);
  border-radius: 9px;
}

.type-text {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 4px;

  strong {
    font-size: 13px;
    color: var(--app-text-1);
  }

  small {
    font-size: 11px;
    line-height: 1.6;
    color: var(--app-text-3);
  }
}

.type-check {
  color: var(--app-primary);
}

.model-select {
  width: 100%;
}

.model-option {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;

  strong {
    font-size: 12.5px;
    color: var(--app-text-1);
  }

  small {
    font-size: 11px;
    color: var(--app-text-3);
  }
}

.field-tip {
  margin-top: 6px;
  font-size: 11px;
  line-height: 1.6;
  color: var(--app-text-3);

  &.warn {
    color: #b45309;
  }
}

@media (max-width: 720px) {
  .kb-gallery {
    grid-template-columns: minmax(0, 1fr);
  }

  .type-grid {
    grid-template-columns: 1fr;
  }
}
</style>
