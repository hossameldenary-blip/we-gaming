import { createClient, type Session, type SupabaseClient } from '@supabase/supabase-js'
import { getMeta, saveIdentity, setMeta } from './localDb'
import type { Identity } from './types'
import { newId } from './utils.ts'
import { APP_VERSION } from './version'

const projectUrl = import.meta.env.VITE_SUPABASE_URL?.trim().replace(/\/+$/, '') ?? ''
const publishableKey = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY?.trim() ?? ''
const authStorage = typeof window !== 'undefined' ? window.localStorage : undefined

export const supabase: SupabaseClient | null = projectUrl && publishableKey
  ? createClient(projectUrl, publishableKey, {
    auth: {
      autoRefreshToken: true,
      persistSession: true,
      detectSessionInUrl: false,
      // جلسة الدخول تتخزن في localStorage عشان تعيش بعد الريفريش وإعادة فتح الـ APK.
      ...(authStorage ? { storage: authStorage } : {}),
    },
  })
  : null

export function supabaseReady(): boolean {
  return supabase !== null
}

export function cloudBaseUrl(): string {
  return projectUrl
}

function errorText(error: unknown): string {
  if (error instanceof Error) return error.message
  if (typeof error === 'object' && error !== null && 'message' in error) {
    return String(error.message)
  }
  return String(error)
}

function errorStatus(error: unknown): number | undefined {
  if (typeof error === 'object' && error !== null && 'status' in error) {
    const status = Number(error.status)
    return Number.isFinite(status) ? status : undefined
  }
  return undefined
}

function isUnknownIdentity(error: unknown): boolean {
  return /identity.*unknown|unknown.*identity|user.*not found|غير معروف/i.test(errorText(error))
}

async function currentSession(): Promise<Session | null> {
  if (!supabase) throw new Error('أضف إعدادات Supabase في ملف .env.local أولًا.')
  const { data, error } = await supabase.auth.getSession()
  if (error) throw error
  return data.session
}

async function signUpAnonymously(): Promise<Session> {
  if (!supabase) throw new Error('إعدادات Supabase غير مكتملة.')
  const { data, error } = await supabase.auth.signInAnonymously()
  if (error) throw error
  if (!data.session) throw new Error('لم ترجع خدمة الدخول جلسة صالحة.')
  return data.session
}

async function ensureSession(): Promise<Session> {
  const session = await currentSession()
  if (session?.access_token) return session
  return signUpAnonymously()
}

async function directRpc(name: string, args: Record<string, unknown>) {
  if (!supabase) throw new Error('إعدادات Supabase غير مكتملة.')
  return supabase.rpc(name, args)
}

function numericId(value: unknown): number | undefined {
  const parsed = Number(value)
  return Number.isInteger(parsed) && parsed > 0 ? parsed : undefined
}

export async function activateDevice(code: string, username = ''): Promise<Identity> {
  const normalizedCode = code.trim()
  const normalizedName = username.trim()
  if (!normalizedCode) throw new Error('اكتب كود التفعيل.')
  if (!normalizedName) throw new Error('اكتب اسم المستخدم.')
  if (!supabase) throw new Error('إعدادات Supabase غير مكتملة.')

  const savedIdentity = await getMeta<Identity>('identity')
  const fingerprint = savedIdentity?.fingerprint
    ?? await getMeta<string>('device_fingerprint')
    ?? newId()
  await setMeta('device_fingerprint', fingerprint)
  let session = await ensureSession()

  const params = {
    p_code: normalizedCode,
    p_device_fingerprint: fingerprint,
  }
  let response = await directRpc('validate_activation_code', params)
  if (errorStatus(response.error) === 401) {
    const refreshed = await supabase.auth.refreshSession()
    if (!refreshed.error && refreshed.data.session) {
      session = refreshed.data.session
      response = await directRpc('activate_device', params)
    }
  }
  if (response.error && errorStatus(response.error) === 401 && isUnknownIdentity(response.error)) {
    session = await signUpAnonymously()
    response = await directRpc('activate_device', params)
  }
  if (response.error) throw response.error
  const data = (Array.isArray(response.data) ? response.data[0] : response.data) as Record<string, unknown>
  if (!data || data.ok === false) {
    const reason = String(data?.reason ?? '')
    const message = String(data?.message ?? '')
    throw new Error(message || (reason === 'too_many' ? 'حاولت كتير استنى شوية' : 'كود غلط'))
  }
  if (!session.access_token) throw new Error('جلسة الدخول غير صالحة بعد التفعيل.')

  const tenantId = String(data.tenant_id ?? '')
  const branchId = String(data.branch_id ?? '')
  const role = String(data.role ?? '')
  const sessionToken = String(data.session_token ?? '')
  if (!tenantId || !branchId || !role || !sessionToken) {
    throw new Error('رد التفعيل ناقص: tenant_id أو branch_id أو role أو session_token.')
  }
  await setMeta('session_token', sessionToken)
  const deviceId = fingerprint

  const identity: Identity = {
    tenant_id: tenantId,
    branch_id: branchId,
    device_id: deviceId,
    role,
    branch_name: typeof data.branch_name === 'string' ? data.branch_name : undefined,
    activation_code: normalizedCode,
    fingerprint,
    username: normalizedName,
    ...(numericId(data.shift_id) ? { shift_id: numericId(data.shift_id) } : {}),
    ...(numericId(data.user_id) ? { user_id: numericId(data.user_id) } : {}),
  }
  await saveIdentity(identity)
  await setMeta('activation_code', normalizedCode)
  return identity
}

export async function callRpc<T = unknown>(
  name: string,
  args: Record<string, unknown>,
): Promise<T> {
  if (!supabase) throw new Error('إعدادات Supabase غير مكتملة.')
  await ensureSession()
  let response = await directRpc(name, args)
  if (errorStatus(response.error) === 401) {
    const refreshed = await supabase.auth.refreshSession()
    if (!refreshed.error && refreshed.data.session) {
      response = await directRpc(name, args)
    } else {
      const code = await getMeta<string>('activation_code')
      if (code) {
        const activation = await directRpc('validate_activation_code', {
          p_code: code,
          p_device_fingerprint: await getMeta<string>('device_fingerprint') ?? newId(),
        })
        if (!activation.error) {
          const currentIdentity = await getMeta<Identity>('identity')
          if (currentIdentity) await saveIdentity(currentIdentity)
          response = await directRpc(name, args)
        } else if (isUnknownIdentity(activation.error)) {
          await signUpAnonymously()
          const secondActivation = await directRpc('activate_device', {
            p_code: code,
            p_fingerprint: await getMeta<string>('device_fingerprint') ?? newId(),
            p_label: 'Android',
            p_app_version: APP_VERSION,
          })
          if (!secondActivation.error) response = await directRpc(name, args)
          else throw secondActivation.error
        }
      }
    }
  }
  if (response.error) throw response.error
  return response.data as T
}

export async function requestSession(): Promise<Session> {
  return ensureSession()
}

export function explainCloudError(error: unknown): string {
  return errorText(error)
}

export type ActivationCodeRow = {
  id: string
  label: string
  role: string
  expires_at: string | null
  max_devices: number
  devices_used: number
  status: string
  created_at: string
}

export async function getSessionToken(): Promise<string> {
  return (await getMeta<string>('session_token')) ?? ''
}

export async function createActivationCode(
  label: string,
  role: string,
  duration: 'month' | '3months' | 'year' | 'lifetime',
  maxDevices: number,
): Promise<string> {
  const token = await getSessionToken()
  const expiresAt =
    duration === 'month' ? new Date(Date.now() + 30 * 86400000).toISOString()
    : duration === '3months' ? new Date(Date.now() + 90 * 86400000).toISOString()
    : duration === 'year' ? new Date(Date.now() + 365 * 86400000).toISOString()
    : null
  const { data, error } = await supabase!.rpc('create_activation_code', {
    p_token: token,
    p_label: label,
    p_role: role,
    p_expires_at: expiresAt,
    p_max_devices: maxDevices,
  })
  if (error) throw error
  const code = typeof data === 'string' ? data : (Array.isArray(data) ? data[0] : (data as any)?.create_activation_code)
  if (!code) throw new Error('لم يتم إنشاء الكود.')
  return String(code)
}

export async function listActivationCodes(): Promise<ActivationCodeRow[]> {
  const token = await getSessionToken()
  const { data, error } = await supabase!.rpc('list_activation_codes', { p_token: token })
  if (error) throw error
  const rows = Array.isArray(data) ? data : []
  return rows.map((r: any) => ({
    id: String(r.id),
    label: String(r.label ?? ''),
    role: String(r.role ?? ''),
    expires_at: r.expires_at ? String(r.expires_at) : null,
    max_devices: Number(r.max_devices ?? 1),
    devices_used: Number(r.devices_used ?? 0),
    status: String(r.status ?? 'active'),
    created_at: String(r.created_at ?? ''),
  }))
}

export async function revokeActivationCode(id: string): Promise<void> {
  const token = await getSessionToken()
  const { error } = await supabase!.rpc('revoke_activation_code', { p_token: token, p_id: id })
  if (error) throw error
}
