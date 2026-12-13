import { supabase } from './supabase'

export type CustomerProfile = {
  name: string
  phone: string
}

export type PublicRoom = {
  branch_id: string
  branch_name: string
  device_id: string
  local_id: number
  name: string
  hourly_rate: number
  category: string
}

export type BookingRow = {
  client_ref: string
  status: 'pending' | 'approved' | 'rejected' | 'cancelled'
  room_name: string
  start_at: string
  minutes: number
  decided_at?: string | null
}

const TRACKED_REFS_KEY = 'wg-customer-tracked-refs-v1'

export function readTrackedBookingRefs(): string[] {
  try {
    const raw = JSON.parse(localStorage.getItem(TRACKED_REFS_KEY) ?? '[]') as unknown
    if (!Array.isArray(raw)) return []
    return raw.map((value) => String(value)).filter(Boolean)
  } catch {
    return []
  }
}

export function trackBookingRef(ref: string): void {
  const clean = String(ref ?? '').trim()
  if (!clean) return
  const current = readTrackedBookingRefs()
  if (current.includes(clean)) return
  localStorage.setItem(TRACKED_REFS_KEY, JSON.stringify([clean, ...current].slice(0, 100)))
}

export function clearTrackedBookingRefs(): void {
  localStorage.removeItem(TRACKED_REFS_KEY)
}

const PROFILE_KEY = 'wg-customer-profile-v1'

const ROOMS_KEY = 'wg-customer-rooms-v1'

export function readCustomerProfile(): CustomerProfile | null {
  try {
    const raw = JSON.parse(localStorage.getItem(PROFILE_KEY) ?? 'null') as unknown
    if (typeof raw !== 'object' || raw === null) return null
    const value = raw as Record<string, unknown>
    const name = String(value.name ?? '').trim()
    const phone = String(value.phone ?? '').trim()
    return name && phone ? { name, phone } : null
  } catch {
    return null
  }
}

export function saveCustomerProfile(profile: CustomerProfile): void {
  localStorage.setItem(PROFILE_KEY, JSON.stringify(profile))
}

export function clearCustomerProfile(): void {
  localStorage.removeItem(PROFILE_KEY)
}

export function readCachedRooms(): PublicRoom[] {
  try {
    const raw = JSON.parse(localStorage.getItem(ROOMS_KEY) ?? '[]') as unknown
    if (!Array.isArray(raw)) return []
    return raw.filter((item): item is PublicRoom => typeof item === 'object' && item !== null
      && typeof (item as PublicRoom).device_id === 'string'
      && typeof (item as PublicRoom).name === 'string')
  } catch {
    return []
  }
}

function cacheRooms(rooms: PublicRoom[]): void {
  try {
    localStorage.setItem(ROOMS_KEY, JSON.stringify(rooms))
  } catch {
    // الكاش مساعد فقط.
  }
}

function roomFromRpc(value: unknown): PublicRoom {
  const row = value as Record<string, unknown>
  return {
    branch_id: String(row.branch_id ?? ''),
    branch_name: String(row.branch_name ?? ''),
    device_id: String(row.device_id ?? ''),
    local_id: Number(row.local_id ?? 0),
    name: String(row.name ?? 'غرفة'),
    hourly_rate: Number(row.hourly_rate ?? row.hourly_rate_cents ?? 0),
    category: String(row.category ?? ''),
  }
}

export async function fetchPublicRooms(): Promise<PublicRoom[]> {
  if (!supabase) throw new Error('خدمة الحجز غير متاحة الآن. حاول لاحقًا.')
  const { data, error } = await supabase.rpc('public_rooms')
  if (error) throw error
  const rooms = Array.isArray(data) ? data.map(roomFromRpc).filter((room) => room.device_id && room.branch_id) : []
  cacheRooms(rooms)
  return rooms
}

export async function submitBookingRequest(values: {
  branchId: string
  deviceId: string
  clientRef: string
  name: string
  phone: string
  startAt: string
  minutes: number
}): Promise<string> {
  if (!supabase) throw new Error('خدمة الحجز غير متاحة الآن.')
  const { data, error } = await supabase.rpc('submit_booking_request', {
    p_branch_id: values.branchId,
    p_device_id: values.deviceId,
    p_client_ref: values.clientRef,
    p_name: values.name,
    p_phone: values.phone,
    p_start_at: values.startAt,
    p_minutes: values.minutes,
  })
  if (error) throw error
  const row = Array.isArray(data) ? data[0] : data
  return String((row as Record<string, unknown> | null)?.status ?? 'pending')
}

export async function cancelBookingRequest(clientRef: string): Promise<void> {
  if (!supabase) throw new Error('خدمة الحجز غير متاحة الآن.')
  const { error } = await supabase.rpc('cancel_booking_request', { p_client_ref: clientRef })
  if (error) throw error
}

export async function lookupBookings(clientRefs: string[]): Promise<BookingRow[]> {
  if (!supabase || !clientRefs.length) return []
  const { data, error } = await supabase.rpc('lookup_booking_requests', { p_client_refs: clientRefs })
  if (error) throw error
  if (!Array.isArray(data)) return []
  return data.map((value) => {
    const row = value as Record<string, unknown>
    return {
      client_ref: String(row.client_ref ?? ''),
      status: String(row.status ?? 'pending') as BookingRow['status'],
      room_name: String(row.room_name ?? ''),
      start_at: String(row.start_at ?? ''),
      minutes: Number(row.minutes ?? 60),
      decided_at: row.decided_at ? String(row.decided_at) : null,
    }
  }).filter((row) => row.client_ref)
}

export async function branchBookingRequests(branchId: string): Promise<BookingRow[]> {
  if (!supabase || !branchId) return []
  const { data, error } = await supabase.rpc('branch_booking_requests', { p_branch_id: branchId })
  if (error) throw error
  if (!Array.isArray(data)) return []
  return data.map((value) => {
    const row = value as Record<string, unknown>
    return {
      client_ref: String(row.client_ref ?? row.id ?? ''),
      status: String(row.status ?? 'pending') as BookingRow['status'],
      room_name: String(row.room_name ?? ''),
      start_at: String(row.start_at ?? ''),
      minutes: Number(row.minutes ?? 60),
      decided_at: row.decided_at ? String(row.decided_at) : null,
    }
  })
}
