<template>
  <el-select
    :model-value="modelValue"
    class="separator-select"
    multiple
    filterable
    allow-create
    default-first-option
    :placeholder="placeholder || '选择或输入分隔符；留空使用系统默认'"
    @update:model-value="onChange"
  >
    <el-option
      v-for="item in SEPARATOR_OPTIONS"
      :key="item.value"
      :label="item.label"
      :value="item.value"
    />
  </el-select>
</template>

<script setup lang="ts">
defineProps<{ modelValue: string[]; placeholder?: string }>()
const emit = defineEmits<{ 'update:modelValue': [value: string[]] }>()

// 常用分隔符预设，与后端默认分隔符保持一致，参考 WeKnora 的多选分隔符
const SEPARATOR_OPTIONS = [
  { value: '\n\n', label: '双换行 (\\n\\n)' },
  { value: '\n', label: '单换行 (\\n)' },
  { value: '。', label: '中文句号 (。)' },
  { value: '！', label: '感叹号 (！)' },
  { value: '？', label: '问号 (？)' },
  { value: '；', label: '中文分号 (；)' },
  { value: '. ', label: '英文句号 (. )' },
  { value: '! ', label: '英文感叹号 (! )' },
  { value: '? ', label: '英文问号 (? )' },
  { value: '; ', label: '英文分号 (; )' },
  { value: ' ', label: '空格 ( )' },
  { value: '\t', label: '制表符 (\\t)' }
]

function onChange(value: string[]) {
  emit('update:modelValue', value)
}
</script>

<style scoped>
.separator-select {
  width: 100%;
}
</style>
