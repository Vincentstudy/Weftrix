import request from './request'
import type { Preset } from '@/types'

// ---- Preset 配置 ----

export function listPresets() {
  return request.get<Preset[]>('/presets')
}

export function createPreset(data: Partial<Preset>) {
  return request.post<Preset>('/presets', data)
}

export function updatePreset(id: string, data: Partial<Preset>) {
  return request.put<Preset>(`/presets/${id}`, data)
}

export function deletePreset(id: string) {
  return request.delete(`/presets/${id}`)
}

export function activatePreset(id: string) {
  return request.post(`/presets/${id}/activate`)
}
