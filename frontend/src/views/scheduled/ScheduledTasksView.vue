<template>
  <div class="page-container">
    <div class="page-card">
      <div class="page-header">
        <div>
          <h2 class="page-title">定时任务</h2>
          <p class="page-desc">按周期、间隔或单次时间自动执行提示词，结果保留为独立会话</p>
        </div>
        <el-button type="primary" :icon="Plus" @click="openDialog()">新建定时任务</el-button>
      </div>

      <el-table v-loading="loading" :data="tasks" stripe style="width: 100%">
        <el-table-column prop="name" label="任务名称" min-width="180" show-overflow-tooltip>
          <template #default="{ row }">
            <div class="task-name">
              <span>{{ row.name }}</span>
              <span v-if="row.preset_id" class="task-expert">{{ presetName(row.preset_id) }}</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="执行频率" min-width="180">
          <template #default="{ row }">{{ scheduleSummary(row) }}</template>
        </el-table-column>
        <el-table-column label="状态" width="120">
          <template #default="{ row }">
            <el-tag size="small" :type="row.enabled ? 'success' : 'info'" effect="plain">
              {{ row.enabled ? '运行中' : '已暂停' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="下次执行" width="180">
          <template #default="{ row }">{{ formatTime(row.next_run_at) }}</template>
        </el-table-column>
        <el-table-column label="最近执行" width="210">
          <template #default="{ row }">
            <div class="last-run">
              <span>{{ formatTime(row.last_run_at) }}</span>
              <el-tag
                v-if="row.last_status"
                size="small"
                :type="row.last_status === 'error' ? 'danger' : 'success'"
              >
                {{ row.last_status }}
              </el-tag>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="270" fixed="right">
          <template #default="{ row }">
            <el-button
              size="small"
              link
              type="success"
              :loading="runningId === row.id"
              @click="handleRun(row)"
            >
              运行
            </el-button>
            <el-button size="small" link type="warning" @click="handleToggle(row)">
              {{ row.enabled ? '暂停' : '恢复' }}
            </el-button>
            <el-button size="small" link type="primary" @click="openDialog(row)">编辑</el-button>
            <el-button size="small" link type="danger" @click="handleDelete(row)">删除</el-button>
          </template>
        </el-table-column>
        <template #empty>
          <el-empty description="暂无定时任务，点击右上角新建" />
        </template>
      </el-table>
    </div>

    <!-- 新建 / 编辑 -->
    <el-dialog
      v-model="dialogVisible"
      width="900px"
      class="schedule-dialog"
      :close-on-click-modal="false"
    >
      <template #header>
        <div class="dlg-head">
          <h3>{{ editingId ? '编辑定时任务' : '新建定时任务' }}</h3>
          <p>定时任务仅支持「定时执行」一种触发形态</p>
        </div>
      </template>

      <div class="dlg-grid">
        <div class="dlg-main">
          <label class="field-label">名称</label>
          <el-input v-model="form.name" maxlength="64" placeholder="例如：每日核心服务健康巡检" />

          <label class="field-label">提示词</label>
          <div class="prompt-box">
            <el-input
              v-model="form.prompt"
              type="textarea"
              :rows="7"
              resize="none"
              placeholder="输入到点后要执行的提示词…"
            />
            <div class="prompt-tools">
              <el-select
                v-model="form.model_config_id"
                clearable
                placeholder="默认模型"
                size="small"
                class="tool-select"
              >
                <el-option v-for="m in models" :key="m.id" :label="m.name" :value="m.id" />
              </el-select>
              <el-select
                v-model="form.skill_ids"
                multiple
                collapse-tags
                collapse-tags-tooltip
                clearable
                placeholder="技能"
                size="small"
                class="tool-select"
              >
                <el-option
                  v-for="s in skills"
                  :key="s.id"
                  :label="s.name"
                  :value="s.id"
                  :disabled="!s.enabled"
                />
              </el-select>
              <el-select
                v-model="form.preset_id"
                clearable
                placeholder="召唤专家"
                size="small"
                class="tool-select"
              >
                <el-option
                  v-for="p in presets"
                  :key="p.id"
                  :label="p.name"
                  :value="p.id"
                />
              </el-select>
            </div>
          </div>
        </div>

        <div class="dlg-side">
          <div class="side-card">
            <div class="side-status">
              <span class="side-state" :class="{ on: form.enabled }">
                <i class="dot" />{{ form.enabled ? '运行中' : '已暂停' }}
              </span>
              <el-button
                v-if="editingId"
                size="small"
                :loading="toggling"
                @click="toggleFromDialog"
              >
                {{ form.enabled ? '暂停' : '恢复' }}
              </el-button>
            </div>

            <label class="field-label">执行频率</label>
            <el-tabs v-model="form.schedule_type" class="freq-tabs">
              <el-tab-pane label="周期" name="daily" />
              <el-tab-pane label="按间隔" name="interval" />
              <el-tab-pane label="单次" name="once" />
            </el-tabs>

            <div class="freq-body">
              <template v-if="form.schedule_type === 'daily'">
                <el-select v-model="dailyPeriod" class="period-select">
                  <el-option label="每天" value="day" />
                </el-select>
                <el-time-picker
                  v-model="form.daily_time"
                  format="HH:mm"
                  value-format="HH:mm"
                  placeholder="09:00"
                  class="time-picker"
                />
              </template>
              <template v-else-if="form.schedule_type === 'interval'">
                <span class="freq-text">每</span>
                <el-input-number
                  v-model="form.interval_minutes"
                  :min="1"
                  :max="10080"
                  controls-position="right"
                  class="number-input"
                />
                <span class="freq-text">分钟执行</span>
              </template>
              <template v-else>
                <el-date-picker
                  v-model="form.run_at"
                  type="datetime"
                  format="YYYY-MM-DD HH:mm"
                  value-format="YYYY-MM-DDTHH:mm:ss"
                  placeholder="选择执行时间"
                  style="width: 100%"
                />
              </template>
            </div>

            <label class="field-label">有效期</label>
            <el-date-picker
              v-model="form.valid_until"
              type="date"
              value-format="YYYY-MM-DD"
              placeholder="选择生效日期"
              clearable
              style="width: 100%"
            />
            <p class="side-tip">不设置则长期有效</p>
          </div>
        </div>
      </div>

      <template #footer>
        <div class="dlg-footer">
          <el-button v-if="editingId" type="danger" plain @click="deleteFromDialog">删除</el-button>
          <div class="footer-right">
            <el-button :loading="runningId === editingId" @click="runFromDialog">运行</el-button>
            <el-button @click="dialogVisible = false">取消</el-button>
            <el-button type="primary" :loading="saving" @click="handleSave">保存</el-button>
          </div>
        </div>
      </template>
    </el-dialog>

    <!-- 执行结果 -->
    <el-dialog v-model="resultVisible" title="任务执行结果" width="680px">
      <div v-if="runResult" class="run-result">
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="状态">{{ runResult.status }}</el-descriptions-item>
          <el-descriptions-item label="会话">{{ runResult.session_id }}</el-descriptions-item>
        </el-descriptions>
        <pre class="result-text">{{ runResult.result || '（无输出）' }}</pre>
      </div>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus } from '@element-plus/icons-vue'
import { listModels } from '@/api/models'
import { listPresets } from '@/api/presets'
import { listSkills } from '@/api/skills'
import {
  createScheduledTask,
  deleteScheduledTask,
  listScheduledTasks,
  runScheduledTask,
  toggleScheduledTask,
  updateScheduledTask
} from '@/api/scheduledTasks'
import type {
  ModelConfig,
  Preset,
  ScheduledTask,
  ScheduledTaskInput,
  ScheduledTaskRunResult,
  Skill
} from '@/types'

const tasks = ref<ScheduledTask[]>([])
const models = ref<ModelConfig[]>([])
const presets = ref<Preset[]>([])
const skills = ref<Skill[]>([])
const loading = ref(false)
const saving = ref(false)
const toggling = ref(false)
const runningId = ref<string | null>(null)

const dialogVisible = ref(false)
const editingId = ref<string | null>(null)
const dailyPeriod = ref('day')

const emptyForm = (): ScheduledTaskInput => ({
  name: '',
  prompt: '',
  model_config_id: null,
  preset_id: null,
  skill_ids: [],
  schedule_type: 'daily',
  daily_time: '09:00',
  interval_minutes: 60,
  run_at: null,
  valid_until: null,
  enabled: true
})
const form = reactive<ScheduledTaskInput>(emptyForm())

const resultVisible = ref(false)
const runResult = ref<ScheduledTaskRunResult | null>(null)

onMounted(async () => {
  await Promise.all([loadTasks(), loadOptions()])
})

async function loadTasks() {
  loading.value = true
  try {
    const res = await listScheduledTasks()
    tasks.value = res.data
  } finally {
    loading.value = false
  }
}

async function loadOptions() {
  const [modelRes, presetRes, skillRes] = await Promise.all([
    listModels(),
    listPresets(),
    listSkills()
  ])
  models.value = modelRes.data
  presets.value = presetRes.data
  skills.value = skillRes.data
}

function openDialog(row?: ScheduledTask) {
  editingId.value = row?.id ?? null
  Object.assign(form, emptyForm(), {
    name: row?.name ?? '',
    prompt: row?.prompt ?? '',
    model_config_id: row?.model_config_id ?? null,
    preset_id: row?.preset_id ?? null,
    skill_ids: [...(row?.skill_ids ?? [])],
    schedule_type: row?.schedule_type ?? 'daily',
    daily_time: row?.daily_time ?? '09:00',
    interval_minutes: row?.interval_minutes ?? 60,
    run_at: row?.run_at ? toLocalInput(row.run_at) : null,
    valid_until: row?.valid_until ?? null,
    enabled: row?.enabled ?? true
  })
  dailyPeriod.value = 'day'
  dialogVisible.value = true
}

function payload(): ScheduledTaskInput {
  return {
    ...form,
    skill_ids: [...form.skill_ids],
    // 本地时间字符串转带时区的 ISO，后端按 UTC 存储、按本地时间展示
    run_at: form.schedule_type === 'once' && form.run_at ? new Date(form.run_at).toISOString() : null
  }
}

async function handleSave() {
  if (!form.name.trim() || !form.prompt.trim()) {
    ElMessage.warning('任务名称与提示词不能为空')
    return
  }
  if (form.schedule_type === 'once' && !form.run_at) {
    ElMessage.warning('单次任务需要选择执行时间')
    return
  }
  saving.value = true
  try {
    if (editingId.value) {
      await updateScheduledTask(editingId.value, payload())
    } else {
      await createScheduledTask(payload())
    }
    ElMessage.success('保存成功')
    dialogVisible.value = false
    await loadTasks()
  } finally {
    saving.value = false
  }
}

async function handleToggle(row: ScheduledTask) {
  const res = await toggleScheduledTask(row.id)
  ElMessage.success(res.data.enabled ? '已恢复' : '已暂停')
  await loadTasks()
}

async function toggleFromDialog() {
  if (!editingId.value) return
  toggling.value = true
  try {
    const res = await toggleScheduledTask(editingId.value)
    form.enabled = res.data.enabled
    ElMessage.success(res.data.enabled ? '已恢复' : '已暂停')
    await loadTasks()
  } finally {
    toggling.value = false
  }
}

async function handleRun(row: ScheduledTask) {
  runningId.value = row.id
  try {
    const res = await runScheduledTask(row.id)
    runResult.value = res.data
    resultVisible.value = true
    await loadTasks()
  } finally {
    runningId.value = null
  }
}

async function runFromDialog() {
  if (!editingId.value) {
    ElMessage.warning('请先保存任务后再运行')
    return
  }
  const target = tasks.value.find((item) => item.id === editingId.value)
  if (target) await handleRun(target)
}

async function handleDelete(row: ScheduledTask) {
  await ElMessageBox.confirm(`确定删除定时任务「${row.name}」？`, '删除定时任务', {
    type: 'warning'
  })
  await deleteScheduledTask(row.id)
  ElMessage.success('已删除')
  await loadTasks()
}

async function deleteFromDialog() {
  if (!editingId.value) return
  const target = tasks.value.find((item) => item.id === editingId.value)
  if (!target) return
  await ElMessageBox.confirm(`确定删除定时任务「${target.name}」？`, '删除定时任务', {
    type: 'warning'
  })
  await deleteScheduledTask(target.id)
  ElMessage.success('已删除')
  dialogVisible.value = false
  await loadTasks()
}

function presetName(id: string): string {
  return presets.value.find((item) => item.id === id)?.name ?? ''
}

function scheduleSummary(row: ScheduledTask): string {
  if (row.schedule_type === 'daily') return `每天 ${row.daily_time}`
  if (row.schedule_type === 'interval') return `每 ${row.interval_minutes} 分钟`
  return row.run_at ? `单次 ${formatTime(row.run_at)}` : '单次（未设置时间）'
}

function formatTime(value: string | null): string {
  if (!value) return '-'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString()
}

/** ISO 时间 → el-date-picker 需要的本地时间字符串 */
function toLocalInput(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(
    date.getHours()
  )}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`
}
</script>

<style scoped>
.page-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 16px;
}

.task-name {
  display: flex;
  align-items: center;
  gap: 8px;
}

.task-expert {
  padding: 1px 8px;
  font-size: 11px;
  color: #7c3aed;
  background: #f3e8ff;
  border-radius: 999px;
}

.last-run {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
}

.dlg-head h3 {
  margin: 0;
  font-size: 18px;
  font-weight: 700;
  color: #0f172a;
}

.dlg-head p {
  margin: 4px 0 0;
  font-size: 12px;
  color: #94a3b8;
}

.dlg-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.55fr) minmax(0, 1fr);
  gap: 20px;
}

.field-label {
  display: block;
  margin: 14px 0 6px;
  font-size: 13px;
  font-weight: 600;
  color: #334155;
}

.dlg-main .field-label:first-child {
  margin-top: 0;
}

.prompt-box {
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  overflow: hidden;
}

.prompt-box :deep(.el-textarea__inner) {
  border: none;
  box-shadow: none;
  padding: 12px;
}

.prompt-tools {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding: 8px 12px;
  border-top: 1px solid #f1f5f9;
  background: #fafcff;
}

.tool-select {
  width: 168px;
}

.side-card {
  padding: 14px;
  border: 1px solid #e2e8f0;
  border-radius: 14px;
  background: #fbfdff;
}

.side-status {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 6px;
}

.side-state {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  font-weight: 600;
  color: #94a3b8;
}

.side-state .dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: currentcolor;
}

.side-state.on {
  color: #16a34a;
}

.freq-tabs {
  margin-top: 2px;
}

.freq-tabs :deep(.el-tabs__header) {
  margin-bottom: 10px;
}

.freq-tabs :deep(.el-tabs__item) {
  height: 30px;
  line-height: 30px;
  font-size: 13px;
}

.freq-body {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 34px;
}

.period-select {
  width: 104px;
}

.time-picker {
  width: 130px;
}

.number-input {
  width: 128px;
}

.freq-text {
  font-size: 13px;
  color: #64748b;
}

.side-tip {
  margin: 6px 0 0;
  font-size: 11px;
  color: #94a3b8;
}

.dlg-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.footer-right {
  display: flex;
  gap: 8px;
}

.run-result {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.result-text {
  max-height: 380px;
  margin: 0;
  padding: 12px;
  overflow: auto;
  font-size: 12px;
  line-height: 1.7;
  color: #334155;
  white-space: pre-wrap;
  word-break: break-word;
  background: #f8fafc;
  border-radius: 10px;
}
</style>
