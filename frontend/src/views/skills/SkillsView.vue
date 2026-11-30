<template>
  <div class="skills-view">
    <header class="skills-head">
      <div class="head-text">
        <h3>技能</h3>
        <p>可复用的行为指令包：绑定到 Agent 预设后，在该预设的真实会话中注入系统提示词并生效</p>
      </div>
      <div class="head-actions">
        <span class="status-chip" :class="enabledCount ? 'on' : 'off'">
          <i class="status-dot" />
          共 {{ skills.length }} 个 · 启用 {{ enabledCount }}
        </span>
        <el-button :icon="Refresh" circle :loading="loading" @click="load" />
        <el-button :icon="Upload" @click="openUpload">上传技能包</el-button>
        <el-button type="primary" :icon="Plus" @click="openDialog()">新建技能</el-button>
      </div>
    </header>

    <div v-loading="loading" class="skill-grid">
      <el-card
        v-for="skill in skills"
        :key="skill.id"
        class="skill-card"
        :class="[skill.source === 'zip' ? 'zip' : 'manual', { disabled: !skill.enabled }]"
        shadow="never"
      >
        <div class="card-top">
          <div class="skill-avatar">
            <el-icon><MagicStick /></el-icon>
          </div>
          <div class="title-wrap">
            <div class="skill-name" :title="skill.name">{{ skill.name }}</div>
            <div class="skill-meta">
              <span class="source-pill">{{ skill.source === 'zip' ? '技能包' : '手工创建' }}</span>
              <span v-if="skill.files?.length">{{ skill.files.length }} 个文件</span>
            </div>
          </div>
          <span class="state" :class="skill.enabled ? 'on' : 'off'">
            <i class="state-dot" />{{ skill.enabled ? '启用' : '停用' }}
          </span>
        </div>

        <div class="skill-owner">
          <span class="owner-avatar">
            <el-icon v-if="!skill.author"><UserFilled /></el-icon>
            <template v-else>{{ authorInitial(skill) }}</template>
          </span>
          <div class="owner-text">
            <span class="owner-name" :title="skill.author || '管理员'">
              {{ skill.author || '管理员' }}
            </span>
            <span class="owner-role">
              {{ skill.author ? (skill.source === 'zip' ? '技能包上传者' : '技能创建者') : '历史技能' }}
            </span>
          </div>
          <span class="bound-chip" :class="{ none: !skill.bound_agent_count }">
            <el-icon><Connection /></el-icon>
            {{ skill.bound_agent_count ? `绑定 ${skill.bound_agent_count} 个 Agent` : '未绑定 Agent' }}
          </span>
        </div>

        <p class="skill-desc">{{ skill.description || '暂无描述' }}</p>
        <div class="skill-instruction">{{ skill.instruction || '（未设置技能指令）' }}</div>

        <div class="skill-footer">
          <span class="updated">更新于 {{ skill.updated_at.slice(0, 10) }}</span>
          <div class="skill-actions">
            <el-button
              size="small"
              link
              :type="skill.enabled ? 'warning' : 'success'"
              @click="handleToggle(skill)"
            >
              {{ skill.enabled ? '停用' : '启用' }}
            </el-button>
            <el-button size="small" link type="primary" @click="openDialog(skill)">编辑</el-button>
            <el-button
              v-if="skill.package_name"
              size="small"
              link
              type="info"
              @click="handleDownload(skill)"
            >
              下载包
            </el-button>
            <el-button size="small" link type="danger" @click="handleDelete(skill)">删除</el-button>
          </div>
        </div>
      </el-card>
      <el-empty v-if="!skills.length && !loading" description="暂无技能，可新建或上传 .zip 技能包" />
    </div>

    <el-dialog
      v-model="dialogVisible"
      :title="editingId ? '编辑技能' : '新建技能'"
      width="680px"
      append-to-body
      destroy-on-close
    >
      <el-form :model="form" label-width="88px">
        <el-form-item label="名称" required>
          <el-input
            v-model="form.name"
            maxlength="64"
            show-word-limit
            placeholder="如 变更风险评估 / 日志排查规范"
          />
        </el-form-item>
        <el-form-item label="描述">
          <el-input v-model="form.description" maxlength="256" placeholder="简要说明技能适用场景" />
        </el-form-item>
        <el-form-item label="技能指令" required class="instruction-item">
          <div class="instruction-toolbar">
            <el-button
              link
              size="small"
              type="primary"
              :icon="FullScreen"
              @click="instructionFullscreenVisible = true"
            >
              全屏编辑
            </el-button>
          </div>
          <el-input
            v-model="form.instruction"
            type="textarea"
            :rows="12"
            placeholder="写明触发条件、执行步骤与输出要求，例如：&#10;当用户提出变更上线时：&#10;1. 先列出影响面与回滚方案；&#10;2. 逐项给出风险等级与验证命令；&#10;3. 最后输出「风险评估完成」标记。"
          />
          <div class="form-tip">
            绑定该技能的预设会在每轮对话把这段指令注入系统提示词，请写成可执行的行为约束
          </div>
        </el-form-item>
        <el-form-item label="启用">
          <el-switch v-model="form.enabled" />
          <div class="form-tip">停用后技能保留在预设绑定关系中，但不会注入对话</div>
        </el-form-item>
        <el-form-item v-if="editingSkill?.source === 'zip'" label="来源">
          <div class="source-line">
            <el-tag size="small" type="warning" effect="plain">技能包</el-tag>
            <span class="source-package">{{ editingSkill.package_name }}</span>
            <span class="source-count">{{ editingSkill.files?.length || 0 }} 个文件</span>
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="handleSave">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="instructionFullscreenVisible"
      title="技能指令 · 全屏编辑"
      fullscreen
      class="instruction-fullscreen-dialog"
      append-to-body
      destroy-on-close
    >
      <el-input
        v-model="form.instruction"
        class="instruction-fullscreen-input"
        type="textarea"
        resize="none"
        placeholder="写明触发条件、执行步骤与输出要求，例如：&#10;当用户提出变更上线时：&#10;1. 先列出影响面与回滚方案；&#10;2. 逐项给出风险等级与验证命令；&#10;3. 最后输出「风险评估完成」标记。"
      />
      <template #footer>
        <span class="instruction-fullscreen-count">{{ form.instruction.length }} 字</span>
        <el-button type="primary" @click="instructionFullscreenVisible = false">完成</el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="uploadVisible"
      title="上传技能包"
      width="680px"
      append-to-body
      destroy-on-close
      @closed="resetUpload"
    >
      <div class="upload-intro">
        <div class="upload-badge"><el-icon><UploadFilled /></el-icon></div>
        <div>
          <div class="upload-title">从 .zip 技能包导入</div>
          <p>自动读取包内的 SKILL.md 或 skill.yaml 生成技能，其余文件作为附件一并保存</p>
        </div>
      </div>

      <el-upload
        ref="uploadRef"
        class="skill-uploader"
        drag
        :auto-upload="false"
        :show-file-list="false"
        accept=".zip"
        :on-change="handleFileChange"
      >
        <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
        <div class="el-upload__text">拖拽技能包到此处，或 <em>点击选择</em></div>
        <template #tip>
          <div class="el-upload__tip">仅支持 .zip，单包不超过 20MB，包内文件不超过 300 个</div>
        </template>
      </el-upload>

      <div v-if="selectedFile" class="upload-file">
        <el-icon><Document /></el-icon>
        <span class="file-name" :title="selectedFile.name">{{ selectedFile.name }}</span>
        <span class="file-size">{{ fileSizeText }}</span>
        <el-button link type="danger" @click="clearSelectedFile">移除</el-button>
      </div>

      <div class="package-structure">
        <div class="structure-title">技能包结构示例</div>
        <pre>my-skill.zip
├─ SKILL.md      # 技能正文，可含 name / description frontmatter
├─ skill.yaml    # 或使用 YAML 清单（name / description / instruction）
└─ scripts/…     # 其余文件作为附件保存</pre>
      </div>

      <template #footer>
        <el-button @click="uploadVisible = false">取消</el-button>
        <el-button
          type="primary"
          :loading="importing"
          :disabled="!selectedFile"
          @click="handleImport"
        >
          导入技能
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { UploadFile, UploadInstance } from 'element-plus'
import { Connection, Document, FullScreen, MagicStick, Plus, Refresh, Upload, UploadFilled, UserFilled } from '@element-plus/icons-vue'
import {
  createSkill,
  deleteSkill,
  downloadSkillPackage,
  importSkill,
  listSkills,
  toggleSkill,
  updateSkill
} from '@/api/skills'
import type { Skill } from '@/types'

const MAX_PACKAGE_SIZE = 20 * 1024 * 1024

const skills = ref<Skill[]>([])
const loading = ref(false)
const saving = ref(false)
const dialogVisible = ref(false)
const instructionFullscreenVisible = ref(false)
const editingId = ref<string | null>(null)
const editingSkill = ref<Skill | null>(null)

const uploadVisible = ref(false)
const importing = ref(false)
const selectedFile = ref<File | null>(null)
const uploadRef = ref<UploadInstance>()

const form = reactive({
  name: '',
  description: '',
  instruction: '',
  enabled: true
})

const enabledCount = computed(() => skills.value.filter((skill) => skill.enabled).length)

function authorInitial(skill: Skill) {
  return (skill.author || '管理员').slice(0, 1).toUpperCase()
}
const fileSizeText = computed(() => {
  const size = selectedFile.value?.size ?? 0
  if (size < 1024 * 1024) return `${Math.max(1, Math.round(size / 1024))} KB`
  return `${(size / (1024 * 1024)).toFixed(2)} MB`
})

async function load() {
  loading.value = true
  try {
    const res = await listSkills()
    skills.value = res.data
  } finally {
    loading.value = false
  }
}

function openDialog(row?: Skill) {
  editingId.value = row?.id ?? null
  editingSkill.value = row ?? null
  Object.assign(form, {
    name: row?.name ?? '',
    description: row?.description ?? '',
    instruction: row?.instruction ?? '',
    enabled: row?.enabled ?? true
  })
  dialogVisible.value = true
}

async function handleSave() {
  if (!form.name.trim()) {
    ElMessage.warning('名称不能为空')
    return
  }
  if (!form.instruction.trim()) {
    ElMessage.warning('技能指令不能为空')
    return
  }
  saving.value = true
  try {
    const payload = {
      name: form.name.trim(),
      description: form.description.trim(),
      instruction: form.instruction,
      enabled: form.enabled
    }
    if (editingId.value) {
      await updateSkill(editingId.value, payload)
    } else {
      await createSkill(payload)
    }
    ElMessage.success('保存成功')
    dialogVisible.value = false
    await load()
  } finally {
    saving.value = false
  }
}

async function handleToggle(skill: Skill) {
  const res = await toggleSkill(skill.id)
  const index = skills.value.findIndex((item) => item.id === skill.id)
  if (index >= 0) skills.value[index] = res.data
  ElMessage.success(res.data.enabled ? '技能已启用' : '技能已停用')
}

async function handleDelete(skill: Skill) {
  try {
    await ElMessageBox.confirm(
      `确定删除技能「${skill.name}」？已绑定该技能的预设会自动解绑`,
      '删除技能',
      { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  await deleteSkill(skill.id)
  ElMessage.success('已删除')
  await load()
}

function openUpload() {
  selectedFile.value = null
  uploadVisible.value = true
}

function handleFileChange(file: UploadFile) {
  const raw = file.raw
  if (!raw) return
  if (!raw.name.toLowerCase().endsWith('.zip')) {
    ElMessage.warning('仅支持 .zip 技能包')
    uploadRef.value?.clearFiles()
    return
  }
  if (raw.size > MAX_PACKAGE_SIZE) {
    ElMessage.warning('技能包不能超过 20MB')
    uploadRef.value?.clearFiles()
    return
  }
  selectedFile.value = raw
}

function clearSelectedFile() {
  selectedFile.value = null
  uploadRef.value?.clearFiles()
}

function resetUpload() {
  selectedFile.value = null
  importing.value = false
  uploadRef.value?.clearFiles()
}

async function handleImport() {
  if (!selectedFile.value) {
    ElMessage.warning('请先选择 .zip 技能包')
    return
  }
  importing.value = true
  try {
    const res = await importSkill(selectedFile.value)
    ElMessage.success(`已导入技能「${res.data.name}」`)
    uploadVisible.value = false
    await load()
  } finally {
    importing.value = false
  }
}

async function handleDownload(skill: Skill) {
  const res = await downloadSkillPackage(skill.id)
  const url = URL.createObjectURL(res.data)
  const link = document.createElement('a')
  link.href = url
  link.download = skill.package_name || `${skill.name}.zip`
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}

onMounted(load)
</script>

<style scoped lang="scss">
.skills-view {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 18px 20px;
}

.skills-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.head-text h3 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: var(--app-text-1);
  letter-spacing: 0.2px;
}

.head-text p {
  margin: 5px 0 0;
  font-size: 12px;
  line-height: 1.5;
  color: var(--app-text-3);
}

.head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: none;
}

.status-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 26px;
  padding: 0 11px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 500;
  color: var(--app-text-3);
  background: var(--app-surface-soft);
  border: 1px solid transparent;
  transition: all 0.2s ease;
}

.status-chip.on {
  color: #16a34a;
  background: rgba(22, 163, 74, 0.1);
  border-color: rgba(22, 163, 74, 0.22);
}

.status-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
}

.status-chip.on .status-dot {
  box-shadow: 0 0 0 3px rgba(22, 163, 74, 0.16);
}

.skill-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(330px, 1fr));
  gap: 16px;
  min-height: 120px;
}

.skill-card {
  position: relative;
  overflow: hidden;
  border: 1px solid var(--app-border);
  border-radius: 14px;
  transition: transform 0.22s ease, box-shadow 0.22s ease, border-color 0.22s ease;

  &::before {
    position: absolute;
    inset: 0 0 auto;
    height: 3px;
    content: '';
    background: linear-gradient(90deg, #4f8cff, #7c5cff);
  }

  &.zip::before {
    background: linear-gradient(90deg, #f59e0b, #f97316);
  }

  &:hover {
    border-color: rgba(79, 140, 255, 0.35);
    box-shadow: 0 14px 30px rgba(15, 23, 42, 0.1);
    transform: translateY(-3px);
  }

  &.disabled {
    opacity: 0.7;
  }

  :deep(.el-card__body) {
    display: flex;
    flex-direction: column;
    gap: 10px;
    height: 100%;
    padding: 16px 16px 14px;
  }
}

.card-top {
  display: flex;
  align-items: flex-start;
  gap: 10px;
}

.skill-avatar {
  display: grid;
  flex: none;
  place-items: center;
  width: 40px;
  height: 40px;
  font-size: 19px;
  color: #fff;
  background: linear-gradient(135deg, #4f8cff, #7c5cff);
  border-radius: 12px;
  box-shadow: 0 6px 14px rgba(79, 140, 255, 0.25);
}

.skill-card.zip .skill-avatar {
  background: linear-gradient(135deg, #f59e0b, #f97316);
  box-shadow: 0 6px 14px rgba(249, 115, 22, 0.24);
}

.skill-card.disabled .skill-avatar {
  filter: grayscale(0.55);
}

.title-wrap {
  flex: 1;
  min-width: 0;
}

.skill-name {
  overflow: hidden;
  font-size: 15px;
  font-weight: 600;
  color: var(--app-text-1);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.skill-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 5px;
  font-size: 11px;
  color: var(--app-text-3);
}

.source-pill {
  padding: 1px 7px;
  font-size: 11px;
  font-weight: 500;
  color: #4f7cff;
  background: rgba(79, 140, 255, 0.1);
  border-radius: 999px;
}

.skill-card.zip .source-pill {
  color: #d97706;
  background: rgba(245, 158, 11, 0.12);
}

.skill-owner {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 8px 10px;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 10px;
}

.owner-avatar {
  display: grid;
  flex: none;
  place-items: center;
  width: 28px;
  height: 28px;
  font-size: 12px;
  font-weight: 600;
  color: #fff;
  background: linear-gradient(135deg, #4f8cff, #7c5cff);
  border-radius: 9px;
}

.owner-avatar .el-icon {
  font-size: 14px;
}

.skill-card.zip .owner-avatar {
  background: linear-gradient(135deg, #f59e0b, #f97316);
}

.skill-card.disabled .owner-avatar {
  filter: grayscale(0.55);
}

.owner-text {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
}

.owner-name {
  overflow: hidden;
  font-size: 12px;
  font-weight: 600;
  color: var(--app-text-1);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.owner-role {
  font-size: 10.5px;
  color: var(--app-text-3);
}

.bound-chip {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 4px;
  height: 22px;
  padding: 0 8px;
  font-size: 11px;
  font-weight: 500;
  color: #4f7cff;
  background: rgba(79, 140, 255, 0.1);
  border: 1px solid rgba(79, 140, 255, 0.18);
  border-radius: 999px;
}

.bound-chip.none {
  color: var(--app-text-3);
  background: var(--app-surface);
  border-color: var(--app-border);
}

.bound-chip .el-icon {
  font-size: 12px;
}

.state {
  display: inline-flex;
  flex: none;
  align-items: center;
  gap: 5px;
  height: 22px;
  padding: 0 9px;
  font-size: 11px;
  font-weight: 500;
  border-radius: 999px;
}

.state.on {
  color: #16a34a;
  background: rgba(22, 163, 74, 0.1);
}

.state.off {
  color: var(--app-text-3);
  background: var(--app-surface-soft);
}

.state-dot {
  width: 5px;
  height: 5px;
  background: currentColor;
  border-radius: 50%;
}

.state.on .state-dot {
  box-shadow: 0 0 0 3px rgba(22, 163, 74, 0.15);
}

.skill-desc {
  display: -webkit-box;
  min-height: 18px;
  margin: 0;
  overflow: hidden;
  font-size: 12px;
  line-height: 1.5;
  color: var(--app-text-3);
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}

.skill-instruction {
  display: -webkit-box;
  padding: 10px 12px;
  overflow: hidden;
  font-size: 12px;
  line-height: 1.65;
  color: var(--app-text-2);
  white-space: pre-wrap;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 10px;
  -webkit-line-clamp: 4;
  -webkit-box-orient: vertical;
}

.skill-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-top: 10px;
  margin-top: auto;
  border-top: 1px dashed var(--app-border);
}

.updated {
  flex: none;
  font-size: 11px;
  color: var(--app-text-3);
}

.skill-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 2px;
  justify-content: flex-end;
}

.form-tip {
  width: 100%;
  font-size: 12px;
  line-height: 1.5;
  color: var(--app-text-3);
}

.instruction-toolbar {
  display: flex;
  justify-content: flex-end;
  width: 100%;
  height: 20px;
  margin-bottom: 2px;
}

.source-line {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: var(--app-text-3);
}

.source-package {
  font-weight: 500;
  color: var(--app-text-2);
}

.upload-intro {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 16px;
  margin-bottom: 14px;
  background: linear-gradient(135deg, rgba(79, 140, 255, 0.1), rgba(124, 92, 255, 0.05));
  border: 1px solid rgba(79, 140, 255, 0.18);
  border-radius: 12px;
}

.upload-badge {
  display: grid;
  flex: none;
  place-items: center;
  width: 40px;
  height: 40px;
  font-size: 20px;
  color: #fff;
  background: linear-gradient(135deg, #4f8cff, #7c5cff);
  border-radius: 12px;
  box-shadow: 0 6px 16px rgba(79, 140, 255, 0.28);
}

.upload-title {
  margin-bottom: 3px;
  font-size: 13px;
  font-weight: 600;
  color: var(--app-text-1);
}

.upload-intro p {
  margin: 0;
  font-size: 12px;
  line-height: 1.5;
  color: var(--app-text-3);
}

.skill-uploader :deep(.el-upload-dragger) {
  padding: 26px 16px;
  background: var(--app-surface-soft);
  border: 1.5px dashed rgba(79, 140, 255, 0.35);
  border-radius: 12px;
  transition: all 0.2s ease;
}

.skill-uploader :deep(.el-upload-dragger:hover) {
  background: rgba(79, 140, 255, 0.06);
  border-color: #4f8cff;
}

.skill-uploader :deep(.el-icon--upload) {
  margin-bottom: 6px;
  font-size: 40px;
  color: #4f8cff;
}

.skill-uploader :deep(.el-upload__text) {
  font-size: 13px;
  color: var(--app-text-2);
}

.skill-uploader :deep(.el-upload__text em) {
  font-style: normal;
  font-weight: 600;
  color: #4f8cff;
}

.skill-uploader :deep(.el-upload__tip) {
  margin-top: 8px;
  font-size: 12px;
  color: var(--app-text-3);
  text-align: center;
}

.upload-file {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 14px;
  margin-top: 12px;
  font-size: 12px;
  color: var(--app-text-2);
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 10px;
}

.upload-file .file-name {
  flex: 1;
  overflow: hidden;
  font-weight: 500;
  color: var(--app-text-1);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.upload-file .file-size {
  flex: none;
  color: var(--app-text-3);
}

.package-structure {
  margin-top: 14px;
  overflow: hidden;
  border: 1px solid var(--app-border);
  border-radius: 10px;
}

.structure-title {
  padding: 8px 14px;
  font-size: 12px;
  font-weight: 600;
  color: var(--app-text-2);
  background: var(--app-surface-soft);
  border-bottom: 1px solid var(--app-border);
}

.package-structure pre {
  padding: 12px 14px;
  margin: 0;
  overflow-x: auto;
  font-family: 'JetBrains Mono', Consolas, monospace;
  font-size: 12px;
  line-height: 1.7;
  color: var(--app-text-3);
  background: transparent;
}
</style>

<style lang="scss">
/* 全屏弹窗挂载到 body，需使用非 scoped 样式 */
.instruction-fullscreen-dialog.is-fullscreen {
  display: flex;
  flex-direction: column;
  margin: 0;
  height: 100%;

  .el-dialog__body {
    display: flex;
    flex: 1;
    flex-direction: column;
    min-height: 0;
    padding: 16px 24px;
  }

  .instruction-fullscreen-input {
    display: flex;
    flex: 1;
    min-height: 0;
  }

  .el-textarea__inner {
    height: 100% !important;
  }

  .el-dialog__footer {
    display: flex;
    align-items: center;
    gap: 12px;
  }

  .instruction-fullscreen-count {
    margin-right: auto;
    font-size: 12px;
    color: var(--app-text-3);
  }
}
</style>
