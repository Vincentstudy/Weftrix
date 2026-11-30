import request from './request'
import type { Skill } from '@/types'

// ---- 技能管理 ----

export function listSkills() {
  return request.get<Skill[]>('/skills')
}

export function createSkill(data: Partial<Skill>) {
  return request.post<Skill>('/skills', data)
}

export function updateSkill(id: string, data: Partial<Skill>) {
  return request.put<Skill>(`/skills/${id}`, data)
}

export function toggleSkill(id: string) {
  return request.post<Skill>(`/skills/${id}/toggle`)
}

export function deleteSkill(id: string) {
  return request.delete(`/skills/${id}`)
}

/** 上传 .zip 技能包：后端解析 SKILL.md / skill.yaml 生成技能 */
export function importSkill(file: File) {
  const form = new FormData()
  form.append('file', file)
  return request.post<Skill>('/skills/import', form, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 120000
  })
}

/** 下载技能包原始 zip */
export function downloadSkillPackage(id: string) {
  return request.get<Blob>(`/skills/${id}/package`, { responseType: 'blob' })
}
