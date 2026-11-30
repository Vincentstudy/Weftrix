<template>
  <router-view />
</template>

<script setup lang="ts">
import { onMounted } from 'vue'
import { useAppStore } from '@/store/app'

const app = useAppStore()

// 应用启动即恢复上次的明暗模式与主题色，避免首屏闪烁
onMounted(() => app.init())
</script>
