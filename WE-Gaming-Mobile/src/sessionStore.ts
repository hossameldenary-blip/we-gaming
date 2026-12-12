import type { Identity } from './types'

const SESSION_KEY = 'we-gaming.mobile.session.v1'
const DRAFT_NAME_KEY = 'we-gaming.mobile.pending-username'

export type StoredSession = {
  identity: Identity
  username: string
  saved_at: string
}

function localStore(): Storage | null {
  try {
    if (typeof localStorage === 'undefined') return null
    return localStorage
  } catch {
    // المتصفح ممكن يمنع التخزين (وضع خاص/إعدادات صارمة).
    return null
  }
}

function validIdentity(value: unknown): Identity | null {
  if (typeof value !== 'object' || value === null) return null
  const identity = value as Partial<Identity>
  if (!identity.tenant_id || !identity.branch_id || !identity.device_id) return null
  return identity as Identity
}

function parseSession(raw: string | null): StoredSession | null {
  if (!raw) return null
  try {
    const parsed = JSON.parse(raw) as Partial<StoredSession>
    const identity = validIdentity(parsed.identity)
    if (!identity) return null
    const username = typeof parsed.username === 'string'
      ? parsed.username.trim()
      : String(identity.username ?? '').trim()
    return {
      identity: { ...identity, ...(username ? { username } : {}) },
      username,
      saved_at: typeof parsed.saved_at === 'string' ? parsed.saved_at : new Date(0).toISOString(),
    }
  } catch {
    return null
  }
}

/** جلسة التفعيل محفوظة في localStorage عشان تفضل بعد الريفريش وإغلاق التطبيق. */
export function readStoredSession(): StoredSession | null {
  return parseSession(localStore()?.getItem(SESSION_KEY) ?? null)
}

export function readStoredIdentity(): Identity | null {
  return readStoredSession()?.identity ?? null
}

export function writeStoredSession(identity: Identity, username?: string): void {
  const store = localStore()
  if (!store) return
  // لو النداء مش جايب اسم جديد، بنحافظ على الاسم المحفوظ بدل ما نصفّره.
  const previousName = parseSession(store.getItem(SESSION_KEY) ?? null)?.username ?? ''
  const cleanName = (username ?? identity.username ?? previousName).trim()
  const payload: StoredSession = {
    identity: { ...identity, ...(cleanName ? { username: cleanName } : {}) },
    username: cleanName,
    saved_at: new Date().toISOString(),
  }
  try {
    store.setItem(SESSION_KEY, JSON.stringify(payload))
  } catch {
    // التخزين ممتلئ أو مقفول؛ IndexedDB هو المصدر الأساسي.
  }
}

export function clearStoredSession(): void {
  try {
    localStore()?.removeItem(SESSION_KEY)
  } catch {
    // لا شيء نعمله لو التخزين مقفول.
  }
}

export function readDraftUsername(): string {
  try {
    return (localStore()?.getItem(DRAFT_NAME_KEY) ?? '').trim()
  } catch {
    return ''
  }
}

export function writeDraftUsername(username: string): void {
  try {
    const store = localStore()
    if (!store) return
    if (username.trim()) store.setItem(DRAFT_NAME_KEY, username.trim())
    else store.removeItem(DRAFT_NAME_KEY)
  } catch {
    // اختياري: حفظ الاسم أثناء كتابة كود التفعيل.
  }
}

export function clearDraftUsername(): void {
  try {
    localStore()?.removeItem(DRAFT_NAME_KEY)
  } catch {
    // لا شيء.
  }
}
