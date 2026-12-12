import type { MirrorRow } from './types'

export type Room = {
  id: number
  name: string
  hourlyRate: number
  category: string
  maintenance: boolean
  isActive: boolean
  session: Record<string, unknown> | null
}

function isOpen(session: Record<string, unknown>): boolean {
  const status = String(session.status ?? '')
  if (status === 'running' || status === 'paused' || status === 'open') return true
  if (status === 'ended' || status === 'closed') return false
  if (status) return false
  return !session.ended_at
}

function openSessionsByDevice(rows: MirrorRow[]): Map<number, Record<string, unknown>> {
  const map = new Map<number, Record<string, unknown>>()
  const sessions = rows
    .filter((row) => row.entity === 'sessions')
    .slice()
    .sort((left, right) => String(left.row.started_at ?? '').localeCompare(String(right.row.started_at ?? '')))
  for (const row of sessions) {
    const session = row.row
    const id = Number(session.device_id)
    if (!Number.isInteger(id)) continue
    if (isOpen(session)) map.set(id, session)
  }
  return map
}

export function roomsOf(rows: MirrorRow[]): Room[] {
  const openByDevice = openSessionsByDevice(rows)
  const deviceRows = rows.filter((row) => row.entity === 'devices')

  if (deviceRows.length > 0) {
    return deviceRows
      .map((row) => row.row)
      .filter((d) => !d.is_archived)
      .sort((left, right) => {
        const so = Number(left.sort_order ?? 0) - Number(right.sort_order ?? 0)
        if (so !== 0) return so
        return Number(left.id ?? 0) - Number(right.id ?? 0)
      })
      .map((d) => {
        const id = Number(d.id)
        return {
          id,
          name: String(d.name ?? '').trim() || `جهاز ${id}`,
          hourlyRate: Number.isFinite(Number(d.hourly_rate)) && Number(d.hourly_rate) > 0 ? Number(d.hourly_rate) : 0,
          category: String(d.category ?? ''),
          maintenance: Boolean(d.maintenance),
          isActive: d.is_active === undefined ? true : Boolean(d.is_active),
          session: openByDevice.get(id) ?? null,
        }
      })
  }

  // Fallback: build from sessions history.
  const rooms = new Map<number, Room>()
  const sessions = rows
    .filter((row) => row.entity === 'sessions')
    .slice()
    .sort((left, right) => String(left.row.started_at ?? '').localeCompare(String(right.row.started_at ?? '')))

  for (const row of sessions) {
    const session = row.row
    const id = Number(session.device_id)
    if (!Number.isInteger(id)) continue
    const name = String(session.device_name_snapshot ?? '').trim() || `جهاز ${id}`
    const rate = Number(session.hourly_rate)
    const open = isOpen(session)
    const existing = rooms.get(id)
    rooms.set(id, {
      id,
      name,
      hourlyRate: Number.isFinite(rate) && rate > 0 ? rate : (existing?.hourlyRate ?? 0),
      category: existing?.category ?? '',
      maintenance: existing?.maintenance ?? false,
      isActive: existing?.isActive ?? true,
      session: open ? session : (existing?.session && isOpen(existing.session) ? existing.session : null),
    })
  }

  return [...rooms.values()].sort((left, right) => left.id - right.id)
}