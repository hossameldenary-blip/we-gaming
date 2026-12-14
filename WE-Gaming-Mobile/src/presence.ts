import { useCallback, useEffect, useState } from 'react'
import { supabase } from './supabase'

/** الديسكتوب بيكتب نبضة كل دقيقة، واحنا بنعتبره متصل لو آخر نبضة أقل من 3 دقايق. */
export const PRESENCE_FRESH_MS = 3 * 60_000

const CACHE_KEY = 'wg-desktop-presence-v1'

export type DesktopPresence = {
  online: boolean
  lastSeenAt: string | null
}

/** الحساب الوحيد لحالة الديسكتوب: نبضة قديمة أو مفيش نبضة = غير متصل. */
export function evaluatePresence(lastSeenAt: string | null | undefined, now = Date.now()): DesktopPresence {
  const parsed = lastSeenAt ? Date.parse(String(lastSeenAt)) : NaN
  if (!Number.isFinite(parsed)) return { online: false, lastSeenAt: null }
  return { online: now - parsed < PRESENCE_FRESH_MS, lastSeenAt: new Date(parsed).toISOString() }
}

export function readCachedPresence(): string | null {
  try {
    return localStorage.getItem(CACHE_KEY)
  } catch {
    return null
  }
}

function cachePresence(value: string | null): void {
  try {
    if (value) localStorage.setItem(CACHE_KEY, value)
    else localStorage.removeItem(CACHE_KEY)
  } catch {
    // الكاش مساعد فقط، مش مصدر حقيقة.
  }
}

/** بيقرأ آخر نبضة من السحابة. لو الشبكة وقعت بيرجع لآخر نبضة محفوظة وبيقيس عليها نفس القاعدة. */
export async function fetchDesktopPresence(branchId?: string | null): Promise<DesktopPresence> {
  if (!supabase) return evaluatePresence(readCachedPresence())
  try {
    const { data, error } = await supabase.rpc('desktop_presence_read', {
      p_branch_id: branchId || null,
    })
    if (error) throw error
    const rows = Array.isArray(data) ? data as Array<Record<string, unknown>> : []
    let latest: string | null = null
    let latestMs = -Infinity
    for (const row of rows) {
      const iso = row.last_seen_at ? String(row.last_seen_at) : ''
      const ms = Date.parse(iso)
      if (Number.isFinite(ms) && ms > latestMs) {
        latestMs = ms
        latest = new Date(ms).toISOString()
      }
    }
    if (latest) cachePresence(latest)
    return evaluatePresence(latest ?? readCachedPresence())
  } catch {
    return evaluatePresence(readCachedPresence())
  }
}

/** حالة الديسكتوب مع تحديث كل 30 ثانية، وتحديث فوري لما التطبيق يرجع للمقدمة. */
export function useDesktopPresence(branchId: string | null | undefined, enabled = true) {
  const [presence, setPresence] = useState<DesktopPresence>(() => evaluatePresence(readCachedPresence()))

  const refresh = useCallback(async () => {
    if (!enabled) return
    setPresence(await fetchDesktopPresence(branchId ?? null))
  }, [branchId, enabled])

  useEffect(() => {
    if (!enabled) return
    void refresh()
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') void refresh()
    }, 30_000)
    const onForeground = () => {
      if (document.visibilityState === 'visible') void refresh()
    }
    document.addEventListener('visibilitychange', onForeground)
    window.addEventListener('online', onForeground)
    return () => {
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', onForeground)
      window.removeEventListener('online', onForeground)
    }
  }, [refresh, enabled])

  return { presence, refresh }
}
