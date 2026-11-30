/**
 * 助手提问弹窗：缺少必要信息（如文件名）时，前端弹出对话框等待用户输入。
 * 提交 / 跳过都会回传后端，让挂起中的运行继续执行。
 */
<template>
  <el-dialog
    :model-value="!!ask"
    :title="ask?.title || '需要你补充信息'"
    width="680px"
    align-center
    class="ask-dialog"
    :close-on-click-modal="false"
    :close-on-press-escape="false"
    :show-close="false"
    append-to-body
    @opened="focusInput"
  >
    <div v-if="ask" class="ask-dialog-body">
      <div class="ask-question">{{ ask.question }}</div>

      <div v-if="ask.suggestions?.length" class="ask-suggestions">
        <button
          v-for="s in ask.suggestions"
          :key="s"
          type="button"
          class="ask-suggestion"
          :class="{ active: value === s }"
          @click="value = s"
        >
          {{ s }}
        </button>
      </div>

      <el-input
        ref="inputRef"
        v-model="value"
        :placeholder="ask.placeholder || '请输入…'"
        clearable
        @keyup.enter="submit"
      />

      <div class="ask-tip">提交后助手会带着你的回答继续执行任务</div>
    </div>

    <template #footer>
      <el-button :disabled="submitting" @click="skip">跳过</el-button>
      <el-button type="primary" :loading="submitting" @click="submit">提交</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { answerAsk } from '@/api/chat'
import type { AskPayload } from '@/types'

const props = defineProps<{ ask: AskPayload | null }>()
const emit = defineEmits<{ (e: 'done', askId: string, answer: string): void }>()

const inputRef = ref()
const value = ref('')
const submitting = ref(false)

// 新提问出现时清空上一次的输入
watch(
  () => props.ask?.askId,
  () => {
    value.value = ''
  }
)

function focusInput() {
  nextTick(() => inputRef.value?.focus?.())
}

async function submit() {
  const ask = props.ask
  if (!ask || submitting.value) return
  if (!value.value.trim()) {
    ElMessage.warning('请先输入内容，或点击「跳过」')
    return
  }
  await send(value.value.trim())
}

async function skip() {
  if (!props.ask || submitting.value) return
  await send('')
}

async function send(answer: string) {
  const ask = props.ask
  if (!ask) return
  submitting.value = true
  try {
    await answerAsk(ask.askId, answer)
    emit('done', ask.askId, answer)
  } catch {
    // 请求异常由 axios 拦截器统一提示，保持弹窗以便重试
  } finally {
    submitting.value = false
  }
}
</script>

<style scoped lang="scss">
.ask-question {
  margin-bottom: 12px;
  font-size: 14px;
  line-height: 1.7;
  color: var(--app-text-1);
}

.ask-suggestions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 12px;
}

.ask-suggestion {
  padding: 4px 12px;
  font-size: 12.5px;
  color: #334155;
  cursor: pointer;
  background: #fff;
  border: 1px solid rgb(148 163 184 / 32%);
  border-radius: 999px;
  transition: all 0.16s;

  &:hover,
  &.active {
    color: var(--app-primary);
    border-color: rgb(93 135 255 / 60%);
    background: rgb(93 135 255 / 8%);
  }
}

.ask-tip {
  margin-top: 10px;
  font-size: 12px;
  color: var(--app-text-3);
}

:deep(.el-dialog__body) {
  padding-top: 8px;
}
</style>
