/** 差异摘录签收与修订迁入工作流 API 封装。 */
import { request } from './client'
import type { EntryRow } from '@/data/types'

const BASE = '/api/diff-workflow'

export interface WorkflowState {
  versions: EntryRow[]
  reports: EntryRow[]
  excerpts: EntryRow[]
  applications: EntryRow[]
  qualifications: EntryRow[]
  migrations: EntryRow[]
  publish_orders: EntryRow[]
}

async function json<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await request(`${BASE}${path}`, init)
  const body = await response.json().catch(() => ({}))
  if (!response.ok) {
    const detail = (body as { detail?: string }).detail
    throw new Error(typeof detail === 'string' ? detail : `请求失败（${response.status}）`)
  }
  return body as T
}

function post<T>(path: string, payload: Record<string, unknown>): Promise<T> {
  return json<T>(path, { method: 'POST', body: JSON.stringify(payload) })
}

export const diffApi = {
  state: () => json<WorkflowState>('/state'),
  reset: () => post<{ ok: boolean; message: string }>('/reset', {}),
  loadSample: (operator: string) =>
    post<{ ok: boolean; message: string; report: EntryRow }>('/sample', { operator }),

  createReportFromTexts: (payload: {
    original_text: string
    revised_text: string
    name?: string
    operator: string
    original_name?: string
    revised_name?: string
  }) => post<{ ok: boolean; report: EntryRow }>('/reports', payload),

  getReport: (id: number | string) => json<EntryRow>(`/reports/${id}`),

  signExcerpt: (id: number, operator: string, remark = '') =>
    post<{ ok: boolean; message: string; excerpt: EntryRow; qualification: EntryRow | null }>(
      `/excerpts/${id}/sign`,
      { operator, remark },
    ),

  createApplication: (payload: Record<string, unknown>) =>
    post<{ ok: boolean; message: string; application?: EntryRow; duplicate?: boolean }>(
      '/applications',
      payload,
    ),

  acceptApplication: (id: number, payload: { operator: string; mode: 'freeze' | 'current'; version_id?: number }) =>
    post<{ ok: boolean; message: string; application: EntryRow; resolution: EntryRow }>(
      `/applications/${id}/accept`,
      payload,
    ),

  verifyCurrent: (id: number, versionId: number, operator: string) =>
    post<{ ok: boolean; message: string; application: EntryRow; resolution: EntryRow }>(
      `/applications/${id}/verify-current`,
      { version_id: versionId, operator },
    ),

  transfer: (id: number, payload: { operator: string; to: string; target_version_id: number }) =>
    post<{ ok: boolean; message: string; migration: EntryRow }>(
      `/applications/${id}/transfer`,
      payload,
    ),

  createMigration: (
    appId: number,
    payload: { operator: string; assignee: string; target_version_id: number; route?: 'approve' | 'transfer' },
  ) =>
    post<{ ok: boolean; message: string; migration: EntryRow; duplicate?: boolean }>(
      `/applications/${appId}/migrations`,
      payload,
    ),

  reverifyMigration: (id: number, operator: string) =>
    post<{ ok: boolean; message: string; migration: EntryRow; resolution: EntryRow }>(
      `/migrations/${id}/reverify`,
      { operator },
    ),

  applyMigration: (id: number, operator: string) =>
    post<{ ok: boolean; message: string; migration: EntryRow; final_location?: EntryRow }>(
      `/migrations/${id}/apply`,
      { operator },
    ),

  issueMigration: (id: number, operator: string) =>
    post<{ ok: boolean; message: string; migration: EntryRow; final_location?: EntryRow }>(
      `/migrations/${id}/issue`,
      { operator },
    ),

  createPublishOrder: (versionId: number, operator: string) =>
    post<{ ok: boolean; order: EntryRow; evaluation: EntryRow }>('/publish-orders', {
      version_id: versionId,
      operator,
    }),

  attemptPublish: (id: number, operator: string) =>
    post<{ ok: boolean; published: boolean; message: string; order: EntryRow }>(
      `/publish-orders/${id}/publish`,
      { operator },
    ),

  async exportExcerptsCsv(): Promise<void> {
    const response = await request(`${BASE}/excerpts/export.csv`)
    if (!response.ok) throw new Error('摘录 CSV 导出失败')
    const url = URL.createObjectURL(await response.blob())
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = 'diff-excerpts.csv'
    document.body.appendChild(anchor)
    anchor.click()
    document.body.removeChild(anchor)
    URL.revokeObjectURL(url)
  },
}

/** 复制文本：优先 Clipboard API，非安全上下文回退到临时 textarea。 */
export async function copyText(text: string): Promise<void> {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text)
      return
    }
    throw new Error('clipboard unavailable')
  } catch {
    const textarea = document.createElement('textarea')
    textarea.value = text
    textarea.setAttribute('readonly', '')
    textarea.style.position = 'fixed'
    textarea.style.opacity = '0'
    document.body.appendChild(textarea)
    textarea.select()
    document.execCommand('copy')
    document.body.removeChild(textarea)
  }
}
