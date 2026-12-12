import { cloudBaseUrl, requestSession } from './supabase'
import type { Identity } from './types'

/**
 * القراءة من السحابة فقط. كل كتابة من الموبايل بتمر على outbox في localDb،
 * ومفيش أي إرسال مباشر من الشاشة.
 */
const publishableKey = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY?.trim() ?? ''

export type PullRow = {
  id: number
  op_id: string
  seq: number
  kind: string
  branch_id: string
  created_at: string
  operation_changes?: Array<{
    position?: number
    entity?: string
    entity_id?: string
    action?: string
    snapshot?: Record<string, unknown>
  }>
}

/** GET /rest/v1/operations?select=*,operation_changes(*)&id=gt.<id>&order=id.asc&limit=200 */
export async function pullOperationsPage(
  identity: Identity,
  afterId: number,
  limit = 200,
): Promise<PullRow[]> {
  const session = await requestSession()
  const url = new URL(`${cloudBaseUrl()}/rest/v1/operations`)
  url.searchParams.set('select', 'id,op_id,seq,kind,branch_id,created_at,operation_changes(*)')
  url.searchParams.set('branch_id', `eq.${identity.branch_id}`)
  url.searchParams.set('status', 'eq.applied')
  url.searchParams.set('id', `gt.${afterId}`)
  url.searchParams.set('order', 'id.asc')
  url.searchParams.set('limit', String(limit))
  const response = await fetch(url, {
    headers: {
      apikey: publishableKey,
      Authorization: `Bearer ${session.access_token}`,
      Accept: 'application/json',
    },
  })
  if (!response.ok) {
    throw new Error(`pull فشل (${response.status}): ${await response.text()}`)
  }
  const rows = await response.json() as PullRow[]
  return Array.isArray(rows) ? rows : []
}
