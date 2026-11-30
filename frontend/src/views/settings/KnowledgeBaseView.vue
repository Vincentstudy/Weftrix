<template>
  <div class="kb-view">
    <div class="kb-head">
      <div class="head-text">
        <strong>知识库</strong>
        <small>平台自有知识库 + 第三方 RAG 对接，统一为 Agent 提供可引用的检索能力</small>
      </div>
      <div class="kb-switch" role="tablist">
        <button
          v-for="item in tabs"
          :key="item.key"
          type="button"
          role="tab"
          class="kb-switch-item"
          :class="{ active: activeTab === item.key }"
          :aria-selected="activeTab === item.key"
          @click="switchTab(item.key)"
        >
          <el-icon :size="14"><component :is="item.icon" /></el-icon>
          <span>{{ item.title }}</span>
        </button>
      </div>
    </div>

    <OwnKbPanel v-if="activeTab === 'own'" />
    <ThirdPartyKbPanel v-else />
  </div>
</template>

<script setup lang="ts">
import { ref, type Component } from 'vue'
import { Collection, Connection } from '@element-plus/icons-vue'
import OwnKbPanel from './components/OwnKbPanel.vue'
import ThirdPartyKbPanel from './components/ThirdPartyKbPanel.vue'

type TabKey = 'own' | 'third'

const STORAGE_KEY = 'kb.active_tab'

const tabs: Array<{ key: TabKey; title: string; icon: Component }> = [
  { key: 'own', title: '自有知识库', icon: Collection },
  { key: 'third', title: '第三方知识库', icon: Connection }
]

const stored = localStorage.getItem(STORAGE_KEY) as TabKey | null
const activeTab = ref<TabKey>(stored === 'third' ? 'third' : 'own')

function switchTab(key: TabKey) {
  activeTab.value = key
  localStorage.setItem(STORAGE_KEY, key)
}
</script>

<style scoped lang="scss">
.kb-view {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 18px 20px;
}

.kb-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.head-text {
  display: flex;
  flex-direction: column;
  gap: 3px;

  strong {
    font-size: 14px;
    font-weight: 700;
    color: var(--app-text-1);
  }

  small {
    font-size: 11.5px;
    color: var(--app-text-3);
  }
}

.kb-switch {
  display: inline-flex;
  gap: 4px;
  padding: 3px;
  background: var(--app-surface-soft);
  border: 1px solid var(--app-border);
  border-radius: 999px;
}

.kb-switch-item {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 14px;
  font-size: 12px;
  color: var(--app-text-2);
  cursor: pointer;
  background: transparent;
  border: none;
  border-radius: 999px;
  transition: background-color 0.18s, color 0.18s, box-shadow 0.18s;

  &:hover {
    color: var(--app-text-1);
  }

  &.active {
    font-weight: 600;
    color: var(--app-primary);
    background: var(--app-surface);
    box-shadow: 0 2px 8px rgb(15 23 42 / 8%);
  }
}
</style>
