<template>
  <div class="dep-graph-wrap">
    <el-empty v-if="!tasks.length" class="graph-empty" description="暂无任务" :image-size="80" />
    <div v-else class="graph-scroll">
      <svg
        class="dep-graph"
        :viewBox="`0 0 ${layout.width} ${layout.height}`"
        :style="{
          minWidth: `${layout.width}px`,
          maxWidth: `${Math.round(layout.width * 1.5)}px`,
          margin: '0 auto'
        }"
        role="img"
        aria-label="任务依赖图"
      >
        <defs>
          <marker
            id="team-arrow"
            viewBox="0 0 10 10"
            refX="9"
            refY="5"
            markerWidth="6"
            markerHeight="6"
            orient="auto-start-reverse"
          >
            <path class="arrow-head" d="M0 0 L10 5 L0 10 z" />
          </marker>
          <marker
            id="team-arrow-active"
            viewBox="0 0 10 10"
            refX="9"
            refY="5"
            markerWidth="6"
            markerHeight="6"
            orient="auto-start-reverse"
          >
            <path class="arrow-head-active" d="M0 0 L10 5 L0 10 z" />
          </marker>
        </defs>

        <g class="graph-edges">
          <path
            v-for="edge in layout.edges"
            :key="edge.key"
            :d="edge.path"
            class="graph-edge"
            :class="edgeFlags(edge)"
            :marker-end="isEdgeActive(edge) ? 'url(#team-arrow-active)' : 'url(#team-arrow)'"
          />
        </g>

        <g
          v-for="node in layout.nodes"
          :key="node.task.id"
          class="graph-node"
          :class="[`st-${node.task.status}`, nodeFlags(node)]"
          @mouseenter="hoveredId = node.task.id"
          @mouseleave="hoveredId = ''"
          @click="onNodeClick(node.task)"
        >
          <title>{{ node.task.id }} · {{ node.task.subject }} · {{ node.task.assignee }}</title>
          <rect :x="node.x" :y="node.y" :width="NODE_W" :height="NODE_H" rx="9" />
          <text class="node-id" :x="node.x + 12" :y="node.y + 21">{{ node.task.id }}</text>
          <text class="node-subject" :x="node.x + 12" :y="node.y + 40">
            {{ truncate(node.task.subject, 13) }}
          </text>
          <circle class="node-dot" :cx="node.x + 15" :cy="node.y + 53" r="3" />
          <text class="node-assignee" :x="node.x + 23" :y="node.y + 56">
            {{ truncate(node.task.assignee, 8) }}
          </text>
          <text
            class="node-status"
            :x="node.x + NODE_W - 12"
            :y="node.y + 56"
            text-anchor="end"
          >
            {{ statusText(node.task.status) }}
          </text>
        </g>
      </svg>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import type { AgentTeamTask, AgentTeamTaskStatus } from '@/types'

const props = defineProps<{
  tasks: AgentTeamTask[]
  focusedMember?: string
}>()

const emit = defineEmits<{
  'select-task': [task: AgentTeamTask]
  'focus-member': [name: string]
}>()

const NODE_W = 176
const NODE_H = 64
const GAP_X = 64
const GAP_Y = 16
const PAD = 22

interface PlacedNode {
  task: AgentTeamTask
  x: number
  y: number
  layer: number
  row: number
}

interface GraphEdge {
  key: string
  from: string
  to: string
  path: string
}

interface GraphLayout {
  nodes: PlacedNode[]
  edges: GraphEdge[]
  width: number
  height: number
  parents: Map<string, string[]>
  children: Map<string, string[]>
  assigneeOf: Map<string, string>
}

const hoveredId = ref('')

const layout = computed<GraphLayout>(() => buildLayout(props.tasks))

const relatedIds = computed<Set<string> | null>(() => {
  const start = hoveredId.value
  if (!start) return null
  const { parents, children } = layout.value
  const set = new Set<string>([start])
  const walk = (next: (id: string) => string[]) => {
    const stack: string[] = [start]
    while (stack.length) {
      const current = stack.pop() as string
      for (const id of next(current)) {
        if (!set.has(id)) {
          set.add(id)
          stack.push(id)
        }
      }
    }
  }
  walk((id) => parents.get(id) || [])
  walk((id) => children.get(id) || [])
  return set
})

function buildLayout(tasks: AgentTeamTask[]): GraphLayout {
  const parents = new Map<string, string[]>()
  const children = new Map<string, string[]>()
  const assigneeOf = new Map<string, string>()
  const ids = new Set(tasks.map((task) => task.id))

  for (const task of tasks) {
    const deps = [...new Set(task.dependencies.filter((id) => ids.has(id) && id !== task.id))]
    parents.set(task.id, deps)
    children.set(task.id, [])
    assigneeOf.set(task.id, task.assignee)
  }
  for (const task of tasks) {
    for (const dep of parents.get(task.id) || []) {
      children.get(dep)?.push(task.id)
    }
  }

  // 拓扑分层：无依赖的任务位于第 0 层
  const indegree = new Map<string, number>()
  const layerOf = new Map<string, number>()
  for (const task of tasks) {
    indegree.set(task.id, (parents.get(task.id) || []).length)
  }
  const queue: string[] = []
  for (const task of tasks) {
    if ((indegree.get(task.id) || 0) === 0) {
      layerOf.set(task.id, 0)
      queue.push(task.id)
    }
  }
  let head = 0
  while (head < queue.length) {
    const current = queue[head]
    head += 1
    const base = layerOf.get(current) || 0
    for (const child of children.get(current) || []) {
      if (base + 1 > (layerOf.get(child) || 0)) layerOf.set(child, base + 1)
      const deg = (indegree.get(child) || 1) - 1
      indegree.set(child, deg)
      if (deg === 0) queue.push(child)
    }
  }
  // 循环依赖兜底：未能排序的节点统一放到最后一层
  let maxLayer = 0
  for (const value of layerOf.values()) maxLayer = Math.max(maxLayer, value)
  for (const task of tasks) {
    if (!layerOf.has(task.id)) layerOf.set(task.id, maxLayer + 1)
  }

  const byLayer = new Map<number, AgentTeamTask[]>()
  for (const task of tasks) {
    const layer = layerOf.get(task.id) || 0
    const bucket = byLayer.get(layer)
    if (bucket) bucket.push(task)
    else byLayer.set(layer, [task])
  }
  const layers = [...byLayer.keys()].sort((a, b) => a - b)
  const layerIndex = new Map<number, number>()
  layers.forEach((layer, index) => layerIndex.set(layer, index))
  let maxRows = 1
  for (const bucket of byLayer.values()) maxRows = Math.max(maxRows, bucket.length)

  const nodes: PlacedNode[] = []
  const position = new Map<string, PlacedNode>()
  for (const [layer, bucket] of byLayer) {
    const col = layerIndex.get(layer) || 0
    const offsetY = PAD + ((maxRows - bucket.length) * (NODE_H + GAP_Y)) / 2
    bucket.forEach((task, row) => {
      const placed: PlacedNode = {
        task,
        x: PAD + col * (NODE_W + GAP_X),
        y: offsetY + row * (NODE_H + GAP_Y),
        layer,
        row
      }
      nodes.push(placed)
      position.set(task.id, placed)
    })
  }

  const edges: GraphEdge[] = []
  for (const task of tasks) {
    const to = position.get(task.id)
    if (!to) continue
    for (const dep of parents.get(task.id) || []) {
      const from = position.get(dep)
      if (!from) continue
      edges.push({
        key: `${dep}->${task.id}`,
        from: dep,
        to: task.id,
        path: bezierPath(from, to)
      })
    }
  }

  const layerCount = Math.max(1, layers.length)
  return {
    nodes,
    edges,
    width: PAD * 2 + layerCount * NODE_W + Math.max(0, layerCount - 1) * GAP_X,
    height: PAD * 2 + maxRows * NODE_H + Math.max(0, maxRows - 1) * GAP_Y,
    parents,
    children,
    assigneeOf
  }
}

function bezierPath(from: PlacedNode, to: PlacedNode): string {
  const x1 = from.x + NODE_W
  const y1 = from.y + NODE_H / 2
  const x2 = to.x - 2
  const y2 = to.y + NODE_H / 2
  if (x2 > x1 + 12) {
    const dx = (x2 - x1) / 2
    return `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`
  }
  // 同层或回边：向下绕行，避免箭头穿进节点
  return `M ${x1} ${y1} C ${x1 + 46} ${y1 + 30}, ${x2 - 46} ${y2 + 30}, ${x2} ${y2}`
}

function isEdgeActive(edge: GraphEdge): boolean {
  const related = relatedIds.value
  return Boolean(related?.has(edge.from) && related.has(edge.to))
}

function edgeFlags(edge: GraphEdge): Record<string, boolean> {
  const related = relatedIds.value
  if (related) {
    return {
      active: related.has(edge.from) && related.has(edge.to),
      muted: !(related.has(edge.from) && related.has(edge.to))
    }
  }
  if (props.focusedMember) {
    const assigneeOf = layout.value.assigneeOf
    return {
      active: false,
      muted:
        assigneeOf.get(edge.from) !== props.focusedMember &&
        assigneeOf.get(edge.to) !== props.focusedMember
    }
  }
  return { active: false, muted: false }
}

function nodeFlags(node: PlacedNode): Record<string, boolean> {
  const related = relatedIds.value
  return {
    hovered: hoveredId.value === node.task.id,
    dimmed: Boolean(related && !related.has(node.task.id)),
    'member-muted': Boolean(
      !related && props.focusedMember && props.focusedMember !== node.task.assignee
    )
  }
}

function onNodeClick(task: AgentTeamTask) {
  emit('select-task', task)
  emit('focus-member', task.assignee)
}

function statusText(status: AgentTeamTaskStatus): string {
  return (
    {
      pending: '等待依赖',
      in_progress: '执行中',
      completed: '完成',
      failed: '失败',
      skipped: '已跳过'
    }[status] || status
  )
}

function truncate(value: string, max: number): string {
  if (!value) return ''
  return value.length > max ? `${value.slice(0, max)}…` : value
}
</script>

<style scoped lang="scss">
.dep-graph-wrap {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
}

.graph-empty {
  margin: auto;
}

.graph-scroll {
  flex: 1;
  min-height: 0;
  padding: 2px 0 6px;
  overflow: auto;
}

.dep-graph {
  display: block;
  width: 100%;
  height: auto;
}

.graph-edge {
  fill: none;
  stroke: var(--app-border-strong);
  stroke-width: 1.4;
  opacity: 0.9;
  transition: stroke 0.16s ease, opacity 0.16s ease;

  &.active {
    stroke: var(--app-primary);
    stroke-width: 2;
    opacity: 1;
  }

  &.muted {
    opacity: 0.14;
  }
}

.arrow-head {
  fill: var(--app-border-strong);
}

.arrow-head-active {
  fill: var(--app-primary);
}

.graph-node {
  cursor: pointer;
  transition: opacity 0.16s ease;

  rect {
    fill: var(--app-surface);
    stroke: var(--app-border-strong);
    stroke-width: 1.2;
    transition: stroke 0.16s ease, fill 0.16s ease;
  }

  .node-id {
    font-size: 11px;
    font-weight: 700;
    fill: var(--app-primary);
  }

  .node-subject {
    font-size: 11px;
    fill: var(--app-text-1);
  }

  .node-assignee,
  .node-status {
    font-size: 10px;
    fill: var(--app-text-3);
  }

  .node-dot {
    fill: #94a3b8;
  }

  &.st-pending rect {
    fill: var(--app-surface-soft);
  }

  &.st-in_progress rect {
    fill: var(--app-primary-softer);
    stroke: var(--app-primary);
  }

  &.st-in_progress .node-dot {
    fill: var(--app-primary);
  }

  &.st-in_progress .node-status {
    fill: var(--app-primary);
  }

  &.st-completed rect {
    fill: rgb(22 163 74 / 8%);
    stroke: #16a34a;
  }

  &.st-completed .node-dot {
    fill: #16a34a;
  }

  &.st-completed .node-status {
    fill: #15803d;
  }

  &.st-failed rect {
    fill: rgb(239 68 68 / 8%);
    stroke: #ef4444;
  }

  &.st-failed .node-dot,
  &.st-failed .node-status {
    fill: #b42318;
  }

  &.st-skipped rect {
    fill: rgb(247 247 244 / 8%);
    stroke: #f59e0b;
  }

  &.st-skipped .node-dot,
  &.st-skipped .node-status {
    fill: #b45309;
  }

  &.hovered {
    filter: drop-shadow(0 3px 6px rgb(16 24 40 / 18%));

    rect {
      stroke-width: 2.2;
    }
  }

  &.dimmed {
    opacity: 0.16;
  }

  &.member-muted {
    opacity: 0.4;
  }
}
</style>
