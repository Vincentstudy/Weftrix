<template>
  <header class="app-header">
    <div class="header-left">
      <button type="button" class="icon-btn" aria-label="切换侧边栏" @click="app.toggleSidebar()">
        <el-icon :size="18">
          <Expand v-if="app.collapsed" />
          <Fold v-else />
        </el-icon>
      </button>
      <el-breadcrumb separator="/" class="crumbs">
        <el-breadcrumb-item>{{ group }}</el-breadcrumb-item>
        <el-breadcrumb-item>{{ title }}</el-breadcrumb-item>
      </el-breadcrumb>
    </div>

    <div class="header-right">
      <button
        type="button"
        class="icon-btn"
        data-testid="theme-toggle"
        :aria-label="app.isDark ? '切换到浅色' : '切换到暗色'"
        :title="app.isDark ? '切换到浅色' : '切换到暗色'"
        @click="app.toggleMode()"
      >
        <el-icon :size="17">
          <Sunny v-if="app.isDark" />
          <Moon v-else />
        </el-icon>
      </button>

      <button
        type="button"
        class="icon-btn"
        data-testid="theme-settings"
        title="主题设置"
        aria-label="主题设置"
        @click="emit('open-settings')"
      >
        <el-icon :size="17"><Setting /></el-icon>
      </button>

      <el-dropdown trigger="click" @command="onCommand">
        <span class="user-entry">
          <span class="avatar">{{ initial }}</span>
          <span class="user-name">{{ username }}</span>
          <el-icon :size="12"><ArrowDown /></el-icon>
        </span>
        <template #dropdown>
          <el-dropdown-menu>
            <el-dropdown-item command="profile" :icon="User">个人中心</el-dropdown-item>
            <el-dropdown-item command="theme" :icon="Sunny">
              {{ app.isDark ? '切换浅色模式' : '切换暗色模式' }}
            </el-dropdown-item>
            <el-dropdown-item command="logout" divided :icon="SwitchButton">退出登录</el-dropdown-item>
          </el-dropdown-menu>
        </template>
      </el-dropdown>
    </div>
  </header>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ArrowDown,
  Expand,
  Fold,
  Moon,
  Setting,
  Sunny,
  SwitchButton,
  User
} from '@element-plus/icons-vue'
import { clearToken, fetchMe } from '@/api/auth'
import { useAppStore } from '@/store/app'
import { groupOf } from '../menus'

const emit = defineEmits<{ (e: 'open-settings'): void }>()

const route = useRoute()
const router = useRouter()
const app = useAppStore()
const username = ref('')

const title = computed(() => (route.meta.title as string) ?? '')
const group = computed(() => groupOf(route.path) || '首页')
const initial = computed(() => (username.value || 'A').slice(0, 1).toUpperCase())

onMounted(async () => {
  try {
    const res = await fetchMe()
    username.value = res.data.username
  } catch {
    /* 401 由拦截器统一处理 */
  }
})

function onCommand(command: string) {
  if (command === 'logout') {
    clearToken()
    router.push('/login')
  } else if (command === 'theme') {
    app.toggleMode()
  } else if (command === 'profile') {
    router.push('/profile')
  }
}
</script>

<style scoped lang="scss">
.app-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  height: var(--app-header-height);
  padding: 0 16px;
  background: var(--app-header-bg);
  border-bottom: 1px solid var(--app-border);
  flex-shrink: 0;
}

.header-left {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}

.crumbs {
  :deep(.el-breadcrumb__inner) {
    font-size: 13px;
    color: var(--app-text-3);
  }

  :deep(.el-breadcrumb__item:last-child .el-breadcrumb__inner) {
    font-weight: 600;
    color: var(--app-text-1);
  }
}

.header-right {
  display: flex;
  align-items: center;
  gap: 8px;
}

.icon-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  padding: 0;
  color: var(--app-text-2);
  cursor: pointer;
  background: transparent;
  border: none;
  border-radius: var(--app-radius-sm);
  transition: background-color 0.18s, color 0.18s;

  &:hover {
    color: var(--app-primary);
    background: var(--app-primary-softer);
  }
}

.user-entry {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 3px 8px 3px 3px;
  cursor: pointer;
  border-radius: 999px;
  transition: background-color 0.18s;
  outline: none;

  &:hover {
    background: var(--app-surface-hover);
  }

  .avatar {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 26px;
    height: 26px;
    font-size: 12px;
    font-weight: 600;
    color: #fff;
    background: linear-gradient(135deg, var(--app-primary), #7c5cfc);
    border-radius: 50%;
  }

  .user-name {
    font-size: 13px;
    color: var(--app-text-2);
  }
}
</style>
