import request from './request'
import type {
  AgentTeamConfig,
  AgentTeamMemberTranscript,
  AgentTeamPlanPreview,
  AgentTeamState,
  AgentTeamSummary
} from '@/types'

// ---- 多 Agent 协作配置 ----

export function getAgentTeamConfig() {
  return request.get<AgentTeamConfig>('/agent-teams/config')
}

export function updateAgentTeamConfig(data: AgentTeamConfig) {
  return request.put<AgentTeamConfig>('/agent-teams/config', data)
}

export function previewAgentTeamPlan(goal: string, useModel = true) {
  return request.post<AgentTeamPlanPreview>('/agent-teams/plan/preview', {
    goal,
    use_model: useModel
  })
}

export function getLatestAgentTeam(sessionId: string) {
  return request.get<{ team: AgentTeamState | null }>(
    `/agent-teams/sessions/${sessionId}/latest`
  )
}

// ---- 多 Agent 协作团队看板 ----

export function listAgentTeams(params?: { limit?: number }) {
  return request.get<{ teams: AgentTeamSummary[]; total: number }>('/agent-teams/teams', {
    params
  })
}

export function getAgentTeam(teamId: string) {
  return request.get<{ team: AgentTeamState | null }>(`/agent-teams/teams/${teamId}`)
}

/** 成员会话回放：任务提示 + 推理/输出 + 工具调用 + 完整产出 */
export function getAgentTeamMemberTranscript(teamId: string, memberName: string) {
  return request.get<AgentTeamMemberTranscript>(
    `/agent-teams/teams/${teamId}/members/${encodeURIComponent(memberName)}/transcript`
  )
}
