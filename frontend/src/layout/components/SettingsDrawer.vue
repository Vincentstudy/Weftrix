<template>
  <el-drawer v-model="visible" title="主题设置" size="320px" :with-header="true">
    <div class="setting-block">
      <div class="setting-title">外观模式</div>
      <div class="mode-row">
        <div
          class="mode-card"
          :class="{ active: !app.isDark }"
          @click="app.setMode('light')"
        >
          <el-icon :size="18"><Sunny /></el-icon>
          <span>浅色</span>
        </div>
        <div class="mode-card" :class="{ active: app.isDark }" @click="app.setMode('dark')">
          <el-icon :size="18"><Moon /></el-icon>
          <span>暗色</span>
        </div>
      </div>
    </div>

    <div class="setting-block">
      <div class="setting-title">主题色</div>
      <div class="color-row">
        <span
          v-for="color in THEME_COLORS"
          :key="color.value"
          class="color-dot"
          :class="{ active: app.primaryColor === color.value }"
          :style="{ background: color.value }"
          :title="color.name"
          @click="app.setPrimaryColor(color.value)"
        >
          <el-icon v-if="app.primaryColor === color.value" :size="12"><Select /></el-icon>
        </span>
      </div>
      <div class="color-name">
        {{ currentColorName }}
      </div>
    </div>

    <div class="setting-block">
      <div class="setting-title">布局</div>
      <div class="layout-row">
        <div class="layout-card active">
          <span class="layout-preview">
            <i class="bar-side" />
            <i class="bar-main" />
          </span>
          <span>纵向布局</span>
        </div>
      </div>
      <p class="setting-tip">当前版本提供纵向布局，支持侧边栏折叠、多标签页与暗色模式。</p>
    </div>

    <div class="setting-block">
      <el-button class="reset-btn" :icon="RefreshLeft" @click="reset">恢复默认</el-button>
    </div>
  </el-drawer>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { Moon, RefreshLeft, Select, Sunny } from '@element-plus/icons-vue'
import { THEME_COLORS, useAppStore } from '@/store/app'

const visible = defineModel<boolean>({ default: false })
const app = useAppStore()

const currentColorName = computed(
  () => THEME_COLORS.find((c) => c.value === app.primaryColor)?.name ?? '自定义'
)

function reset() {
  app.setMode('light')
  app.setPrimaryColor(THEME_COLORS[0].value)
}
</script>

<style scoped lang="scss">
.setting-block {
  padding-bottom: 18px;
  margin-bottom: 18px;
  border-bottom: 1px dashed var(--app-border);

  &:last-child {
    border-bottom: none;
  }
}

.setting-title {
  margin-bottom: 10px;
  font-size: 13px;
  font-weight: 600;
  color: var(--app-text-1);
}

.mode-row {
  display: flex;
  gap: 10px;
}

.mode-card {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  padding: 12px 0;
  font-size: 12.5px;
  color: var(--app-text-2);
  cursor: pointer;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius);
  transition: all 0.18s;

  &.active {
    color: var(--app-primary);
    background: var(--app-primary-soft);
    border-color: var(--app-primary);
  }
}

.color-row {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

.color-dot {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  color: var(--app-primary-text);
  cursor: pointer;
  border-radius: 50%;
  transition: transform 0.15s, box-shadow 0.15s;

  &:hover {
    transform: scale(1.1);
  }

  &.active {
    box-shadow: 0 0 0 3px var(--app-primary-soft);
  }
}

.color-name {
  margin-top: 8px;
  font-size: 12px;
  color: var(--app-text-3);
}

.layout-row {
  display: flex;
  gap: 10px;
}

.layout-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  padding: 10px 14px;
  font-size: 12px;
  color: var(--app-primary);
  background: var(--app-primary-soft);
  border: 1px solid var(--app-primary);
  border-radius: var(--app-radius);
}

.layout-preview {
  display: flex;
  gap: 3px;
  width: 44px;
  height: 28px;
  padding: 3px;
  background: var(--app-surface);
  border-radius: 4px;

  .bar-side {
    width: 10px;
    background: var(--app-border-strong);
    border-radius: 6px;
  }

  .bar-main {
    flex: 1;
    background: var(--app-primary-soft);
    border-radius: 6px;
  }
}

.setting-tip {
  margin: 10px 0 0;
  font-size: 11.5px;
  line-height: 1.6;
  color: var(--app-text-3);
}

.reset-btn {
  width: 100%;
}
</style>
