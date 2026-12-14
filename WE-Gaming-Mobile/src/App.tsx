import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from 'react'
import {
  ArrowDownLeft, Bell, Boxes, Calculator, Check, ChevronLeft, CircleDollarSign,
  Clock3, Coins, CreditCard, Gamepad2, Home, Lock, LogOut, Minus, Package, Plus,
  ReceiptText, RefreshCw, Settings2, ShieldCheck, Smartphone, Table2, Timer,
  Unlock, UserPlus, Users, Wallet, Wifi, WifiOff, X, CalendarClock, CheckCircle2,
  XCircle, Phone, Send, BadgeCheck, Ban, ArrowRight, Download,
} from 'lucide-react'
import { activateDevice, createActivationCode, explainCloudError, listActivationCodes, revokeActivationCode, supabase, supabaseReady } from './supabase'
import type { ActivationCodeRow } from './supabase'
import {
  clearLocalDatabase, enqueueOperation, getIdentity, getLocalEvents, getMeta, getMirrorRows,
  getQueuedOperations, openLocalDatabase, saveIdentity, saveSyncMetrics, setMeta, updateQueuedOperation,
} from './localDb'
import { checkForAppUpdate } from './appUpdate'
import {
  clearDraftUsername, readDraftUsername, readStoredSession, writeDraftUsername, writeStoredSession,
} from './sessionStore'
import { APP_VERSION, BUILD_ID } from './version'
import { createOperation, offsetIso, rowChange, temporaryId } from './operationFactory'
import { buildFinancialOperation, rebuildFinancialOperation } from './financialOps'
import { deviceTabItemSnapshot, deviceTabSnapshot, productQuantitySnapshot, sessionSnapshot } from './snapshotFactory'
import { readSyncSummary, runSync, subscribeToBranch, testConnection } from './syncEngine'
import { buildRoomBookingOperation } from './roomOps'
import { buildTableCloseOperation, buildTableOpenOperation, buildTableOrderOperation } from './cafeOps'
import {
  buildCreditOperation, buildCustomerAddOperation, customerBalances, type CustomerBalance,
} from './customerOps'
import { roomsOf, type Room } from './rooms'
import { newId } from './utils.ts'
import { markWelcomeSeen, resolveWelcome } from './welcome'
import { useDesktopPresence, type DesktopPresence } from './presence'
import { clearMode, readMode, saveMode, type AppMode } from './mode'
import { buildBookingCancelOperation, buildBookingRequestOperation } from './bookingOps'
import { customerQueueRows, refreshCustomerStatuses, syncCustomerQueue, type QueuedBooking } from './bookingQueue'
import {
  branchBookingRequests, fetchPublicRooms, lookupBookings, readCachedRooms,
  readCustomerProfile, readTrackedBookingRefs, saveCustomerProfile, trackBookingRef,
  type BookingRow, type CustomerProfile, type PublicRoom,
} from './customer'
import {
  billableCharge, cafeTableLabel, cafeTabTotal, currentCharge, elapsedSeconds, hallDeviceLabel,
  isOpenSession, isOpenTab, isToday, itemsOfTab,
  openShiftOf, rowsOf, saleOfTab, sessionPayments, sessionTabTotal, shiftLedger,
  shiftOwner, SHIFT_REQUIRED, summarize,
  topProducts, withinLastDays, withinShift, type Summary,
} from './insights'
import type { Entity, Identity, LocalEvent, MirrorRow, QueuedOperation, SyncSummary } from './types'

type Tab = 'home' | 'sessions' | 'orders' | 'payments' | 'inventory' | 'reports' | 'settings'
type Dialog = 'session' | 'order' | 'payment' | 'expense' | 'advance' | 'withdrawal' | 'balance_add' | 'balance_withdraw' | 'queue' | 'booking' | 'table_order' | 'customer_add' | 'credit_charge' | 'credit_payment' | null
type Area = 'hall' | 'cafe'
type ViewData = {
  rows: MirrorRow[]
  events: LocalEvent[]
  queued: QueuedOperation[]
}

const TABS: { id: Tab; label: string; icon: typeof Home }[] = [
  { id: 'home', label: 'الرئيسية', icon: Home },
  { id: 'sessions', label: 'الجلسات', icon: Gamepad2 },
  { id: 'orders', label: 'الطلبات', icon: Package },
  { id: 'payments', label: 'المدفوعات', icon: Wallet },
  { id: 'inventory', label: 'المخزون', icon: Boxes },
  { id: 'reports', label: 'التقارير', icon: ArrowDownLeft },
  { id: 'settings', label: 'الإعدادات', icon: Settings2 },
]

const EMPTY_DATA: ViewData = { rows: [], events: [], queued: [] }

function rowMap(rows: MirrorRow[], entity: Entity): Record<string, unknown>[] {
  return rows.filter((item) => item.entity === entity).map((item) => item.row)
}

function asNumber(value: unknown, fallback = 0): number {
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : fallback
}

function tracksStock(product: Record<string, unknown>): boolean {
  return product.track_stock === undefined || Boolean(product.track_stock)
}

function formatNumber(value: number, fractionDigits = 2): string {
  return new Intl.NumberFormat('en-US', { maximumFractionDigits: fractionDigits }).format(value)
}

function formatMoney(value: number): string {
  return `${formatNumber(value)} ج.م`
}

function formatTime(value: string | null | undefined): string {
  if (!value) return '—'
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return value
  return new Intl.DateTimeFormat('ar-EG-u-nu-latn', {
    hour: '2-digit',
    minute: '2-digit',
    day: 'numeric',
    month: 'short',
  }).format(parsed)
}

function formatClock(value: unknown): string {
  const parsed = new Date(String(value ?? ''))
  if (Number.isNaN(parsed.getTime())) return '—'
  return new Intl.DateTimeFormat('ar-EG-u-nu-latn', {
    hour: '2-digit',
    minute: '2-digit',
  }).format(parsed)
}

function formatDay(value: unknown): string {
  const parsed = new Date(String(value ?? ''))
  if (Number.isNaN(parsed.getTime())) return '—'
  return new Intl.DateTimeFormat('ar-EG-u-nu-latn', {
    day: 'numeric',
    month: 'long',
    year: 'numeric',
  }).format(parsed)
}

function elapsedLabel(seconds: number): string {
  const hours = Math.floor(seconds / 3600)
  const minutes = Math.floor((seconds % 3600) / 60)
  return `${formatNumber(hours, 0)}:${String(minutes).padStart(2, '0')}`
}

function entityRows(data: ViewData, entity: Entity): Record<string, unknown>[] {
  return rowMap(data.rows, entity)
}

function activeTabs(data: ViewData): Record<string, unknown>[] {
  return entityRows(data, 'device_tabs').filter((row) => row.status === 'open')
}

function tabItems(data: ViewData, tabId: unknown): Record<string, unknown>[] {
  return entityRows(data, 'device_tab_items').filter(
    (row) => String(row.tab_id) === String(tabId),
  )
}

function orderTotal(data: ViewData, tabId: unknown): number {
  return tabItems(data, tabId).reduce((sum, item) => sum + asNumber(item.line_total), 0)
}

function cafeTabs(data: ViewData): Record<string, unknown>[] {
  return entityRows(data, 'table_tabs').filter(isOpenTab)
}

function branchLabel(identity: Identity | null, location?: string): string {
  if (!identity?.branch_id) return 'غير مربوط'
  const place = (location ?? '').trim()
  return place || identity.branch_name || 'WE Gaming'
}

function deviceChoices(data: ViewData): { id: string; name: string; rate: number }[] {
  const choices = new Map<string, { id: string; name: string; rate: number }>()
  for (const row of [...entityRows(data, 'sessions'), ...entityRows(data, 'device_tabs')]) {
    if (row.device_id === null || row.device_id === undefined) continue
    const id = String(row.device_id)
    if (!choices.has(id)) {
      choices.set(id, {
        id,
        name: hallDeviceLabel(row),
        rate: Number(row.hourly_rate),
      })
    }
  }
  return [...choices.values()]
}

function productChoices(data: ViewData): Record<string, unknown>[] {
  return entityRows(data, 'products')
    .filter((row) => row.is_active === undefined || Boolean(row.is_active))
    .sort((left, right) => String(left.name ?? '').localeCompare(String(right.name ?? ''), 'ar'))
}

function movementLabel(kind: unknown): string {
  if (kind === 'session') return 'تحصيل جلسة'
  if (kind === 'sale') return 'مبيعات كافيه'
  if (kind === 'out') return 'مصروف'
  if (kind === 'in') return 'إيداع'
  if (kind === 'withdraw') return 'سلفة / سحب'
  return String(kind ?? 'حركة')
}

function friendlyError(error: unknown): string {
  const message = explainCloudError(error)
  if (/failed to fetch|network|offline/i.test(message)) return 'لا يوجد اتصال الآن. بياناتك محفوظة على الهاتف.'
  return message
}

function normalizeRole(role: string): string {
  const roles: Record<string, string> = {
    owner: 'المالك',
    admin: 'مدير',
    manager: 'مدير',
    cashier: 'كاشير',
    staff: 'موظف',
  }
  return roles[role.toLowerCase()] ?? role
}

export default function App() {
  const [mode, setMode] = useState<AppMode | null>(() => readMode())
  const [identity, setIdentity] = useState<Identity | null>(() => readStoredSession()?.identity ?? null)
  // حالة الديسكتوب الحقيقية (نبضة من السحابة) — بتتحدث كل 30 ثانية ولما التطبيق يرجع للمقدمة.
  const { presence } = useDesktopPresence(identity?.branch_id ?? null)
  const [pendingBookings, setPendingBookings] = useState<BookingRow[]>([])
  const [bookingMuted, setBookingMuted] = useState(false)
  const [data, setData] = useState<ViewData>(EMPTY_DATA)
  const [summary, setSummary] = useState<SyncSummary | null>(null)
  const [tab, setTab] = useState<Tab>('home')
  const [area, setArea] = useState<Area>('hall')
  const [dialog, setDialog] = useState<Dialog>(null)
  const [bookingRoom, setBookingRoom] = useState<Room | null>(null)
  const [bookingError, setBookingError] = useState('')
  const [tableOrderTab, setTableOrderTab] = useState<Record<string, unknown> | null>(null)
  const [creditCustomer, setCreditCustomer] = useState<CustomerBalance | null>(null)
  const [syncedSettings, setSyncedSettings] = useState<Record<string, unknown>>({})
  const [loading, setLoading] = useState(() => readStoredSession() === null)
  const [busy, setBusy] = useState(false)
  const [online, setOnline] = useState(navigator.onLine)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [activationCode, setActivationCode] = useState('')
  const [userName, setUserName] = useState(() => {
    const stored = readStoredSession()
    let lastUsername = ''
    try { lastUsername = localStorage.getItem('wg-last-username') ?? '' } catch { lastUsername = '' }
    return stored?.username || stored?.identity.username || readDraftUsername() || lastUsername.trim()
  })
  const [fontScale, setFontScale] = useState(1)
  const [darkMode, setDarkMode] = useState(true)
  const [minimumHour, setMinimumHour] = useState(true)
  const [sessionAlerts, setSessionAlerts] = useState(() => localStorage.getItem('wg-session-alerts') !== 'off')
  const [stockAlerts, setStockAlerts] = useState(() => localStorage.getItem('wg-stock-alerts') !== 'off')
  const [dailySummary, setDailySummary] = useState(() => localStorage.getItem('wg-daily-summary-enabled') !== 'off')
  const [lastCash, setLastCash] = useState<{ amount: number; note: string; at: number } | null>(null)
  const [branchLocation, setBranchLocation] = useState('')
  const [connectionText, setConnectionText] = useState('لم تتم المزامنة بعد')
  // الترحيب بيتحدد مرة واحدة عند فتح التطبيق: أول مرة «مرحبا»، بعدها «مرحبا بك مرة أخرى».
  const [welcome] = useState(() => resolveWelcome())
  const syncInFlight = useRef(false)
  const activationCodeRef = useRef<HTMLInputElement>(null)

  const reload = useCallback(async () => {
    const [rows, events, queued, syncSummary] = await Promise.all([
      getMirrorRows(),
      getLocalEvents(),
      getQueuedOperations(),
      readSyncSummary(),
    ])
    setData({ rows, events, queued })
    if (syncSummary) setSummary(syncSummary)
    const [savedLocation, savedSettings] = await Promise.all([
      getMeta<string>('branch_location'),
      getMeta<Record<string, unknown>>('branch_settings'),
    ])
    if (savedLocation !== null) setBranchLocation(String(savedLocation))
    if (savedSettings && typeof savedSettings === 'object') setSyncedSettings(savedSettings)
  }, [])

  const performSync = useCallback(async (connectionTest = false, fullPull = false, manual = false) => {
    if (!navigator.onLine) {
      setConnectionText('غير متصل — محفوظ محليًا')
      return
    }
    if (syncInFlight.current) return
    syncInFlight.current = true
    setBusy(true)
    setError('')
    if (manual) void checkForAppUpdate()
    try {
      if (!(await getIdentity())) return
      const result = connectionTest ? await testConnection() : await runSync(fullPull)
      setSummary(result)
      const lastSync = result.last_sync_at ? formatTime(result.last_sync_at) : '—'
      const failureMessage = result.error ? friendlyError(result.error) : 'تعذر إكمال المزامنة.'
      setConnectionText(result.ok
        ? `آخر مزامنة ${lastSync} — ${result.pushed} push، ${result.pulled} pull`
        : failureMessage)
      if (result.ok) setNotice(connectionTest ? 'الاتصال بالسحابة تمام.' : '')
      else if (/لا يوجد اتصال/.test(failureMessage)) setError('')
      else setError(failureMessage)
    } catch (syncError) {
      const message = friendlyError(syncError)
      setConnectionText(message)
      if (/لا يوجد اتصال/.test(message)) setError('')
      else setError(message)
    } finally {
      syncInFlight.current = false
      setBusy(false)
      await reload()
    }
  }, [reload])

  useEffect(() => {
    let active = true
    void (async () => {
      try {
        await openLocalDatabase()
        const [savedIdentity, storedSummary, savedScale, savedDark, savedMinimum, savedCash] = await Promise.all([
          getIdentity(),
          readSyncSummary(),
          getMeta<number>('font_scale'),
          getMeta<boolean>('dark_mode'),
          getMeta<boolean>('minimum_hour_enabled'),
          getMeta<{ amount: number; note: string; at: number }>('last_cash_action'),
        ])
        if (!active) return
        if (typeof savedScale === 'number' && savedScale > 0) setFontScale(savedScale)
        if (typeof savedDark === 'boolean') setDarkMode(savedDark)
        if (typeof savedMinimum === 'boolean') setMinimumHour(savedMinimum)
        if (savedCash && Number.isFinite(savedCash.at)) setLastCash(savedCash)
        setIdentity(savedIdentity)
        if (savedIdentity?.username) setUserName(savedIdentity.username)
        if (savedIdentity) {
          // موجود بالفعل في IndexedDB لكن ممكن يكون مش في localStorage (نسخة قديمة).
          writeStoredSession(savedIdentity, savedIdentity.username)
        }
        if (storedSummary) {
          setSummary(storedSummary)
          setConnectionText(storedSummary.error || (storedSummary.ok ? 'متصل' : 'لم تتم المزامنة بعد'))
        }
        await reload()
        if (savedIdentity && navigator.onLine) void performSync(false, true)
      } catch (loadError) {
        if (active) setError(`تعذر فتح التخزين المحلي: ${friendlyError(loadError)}`)
      } finally {
        if (active) setLoading(false)
      }
    })()
    return () => {
      active = false
    }
  }, [performSync, reload])

  useEffect(() => {
    const onlineHandler = () => {
      setOnline(true)
      void performSync(false, true)
    }
    const offlineHandler = () => {
      setOnline(false)
      setConnectionText('غير متصل — محفوظ محليًا')
    }
    window.addEventListener('online', onlineHandler)
    window.addEventListener('offline', offlineHandler)
    // 8 ثواني عشان جلسة جديدة من الكمبيوتر تظهر على التليفون في أقل من 10.
    const timer = window.setInterval(() => {
      if (navigator.onLine && document.visibilityState === 'visible') void performSync()
    }, 8_000)
    return () => {
      window.removeEventListener('online', onlineHandler)
      window.removeEventListener('offline', offlineHandler)
      window.clearInterval(timer)
    }
  }, [performSync])

  // الوقت الحقيقي: أي عملية جديدة على الفرع توصل من السيرفر في لحظتها.
  // الـ 8 ثواني فوق بتفضل شبكة أمان لو الـ realtime اتقطع.
  useEffect(() => {
    if (!identity) return
    const unsubscribe = subscribeToBranch(identity, () => {
      if (navigator.onLine && document.visibilityState === 'visible') void performSync()
    })
    return unsubscribe
  }, [identity, performSync])

  // بعد أول ظهور للواجهة بنعلّم إن الزيارة حصلت، عشان المرة الجاية تبقى «مرحبا بك مرة أخرى».
  useEffect(() => {
    if (identity) markWelcomeSeen()
  }, [identity])

  // إشعارات طلبات الحجز في وضع الإدارة: نفس العداد اللي في الديسكتوب.
  useEffect(() => {
    if (!identity?.branch_id || mode !== 'owner') return
    let active = true
    let previous = -1
    const check = async () => {
      try {
        const rows = await branchBookingRequests(identity.branch_id)
        if (!active) return
        setPendingBookings(rows)
        if (previous >= 0 && rows.length > previous && !bookingMuted
          && 'Notification' in window && Notification.permission === 'granted') {
          const first = rows[rows.length - 1]
          new Notification('طلب حجز جديد', {
            body: `${first.room_name} · ${first.start_at}`,
            tag: 'wg-booking-admin',
          })
        }
        previous = rows.length
      } catch {
        // لو RPC لسه مش منشور، الشاشة تكمل عادي.
      }
    }
    void check()
    const timer = window.setInterval(() => void check(), 15_000)
    return () => {
      active = false
      window.clearInterval(timer)
    }
  }, [identity, mode, bookingMuted])

  useEffect(() => {
    let hiddenAt = 0
    const onVisibility = () => {
      if (document.visibilityState === 'hidden') {
        hiddenAt = Date.now()
        return
      }
      if (!navigator.onLine) return
      const away = hiddenAt ? Date.now() - hiddenAt : 0
      hiddenAt = 0
      // الرجوع للتطبيق بعد فترة = سحب كامل يتخطى أي فجوة، وإلا مزامنة عادية.
      void performSync(false, away > 5 * 60_000)
    }
    const onPageShow = (event: PageTransitionEvent) => {
      if (event.persisted && navigator.onLine) void performSync(false, true)
    }
    document.addEventListener('visibilitychange', onVisibility)
    window.addEventListener('pageshow', onPageShow)
    return () => {
      document.removeEventListener('visibilitychange', onVisibility)
      window.removeEventListener('pageshow', onPageShow)
    }
  }, [performSync])

  // الثيم بيتطبّق على متغيرات CSS قبل الرسم، من غير إعادة بناء أي شاشة.
  useLayoutEffect(() => {
    document.documentElement.dataset.theme = darkMode ? 'dark' : 'light'
    document.documentElement.style.setProperty('--font-scale', String(fontScale))
  }, [darkMode, fontScale])

  const day = useMemo(() => summarize(data.rows, (value) => isToday(value)), [data.rows])
  const week = useMemo(() => summarize(data.rows, withinLastDays(7)), [data.rows])
  const openShift = useMemo(() => openShiftOf(data.rows), [data.rows])
  const rooms = useMemo(() => roomsOf(data.rows), [data.rows])
  const shiftReady = openShift !== null
  const shift = useMemo(
    () => summarize(data.rows, withinShift(openShift)),
    [data.rows, openShift],
  )
  const pendingCount = summary?.pending ?? data.queued.length
  const connected = online && Boolean(summary?.ok)
  const greetingName = (userName || identity?.username || '').trim()
    || (openShift ? shiftOwner(openShift) : '')
    || 'بيك'
  const greetingInitial = Array.from(greetingName)[0] ?? 'W'

  function requireOpenShift(): Record<string, unknown> | null {
    if (openShift) return openShift
    setError(SHIFT_REQUIRED)
    return null
  }

  async function signOutDevice() {
    const confirmed = window.confirm(
      'تسجيل الخروج يمسح تفعيل الجهاز وبيانات الفرع من الموبايل، ويرجّعك لشاشة كود التفعيل. متابعة؟',
    )
    if (!confirmed) return
    setBusy(true)
    setError('')
    try {
      if (supabase) await supabase.auth.signOut()
    } catch {
      // الجلسة ممكن تكون منتهية بالفعل؛ مسح الجهاز هو المهم.
    }
    try {
      await clearLocalDatabase()
    } catch (clearError) {
      setError(`تعذر مسح بيانات الجهاز: ${friendlyError(clearError)}`)
      setBusy(false)
      return
    }
    setIdentity(null)
    setData(EMPTY_DATA)
    setSummary(null)
    setConnectionText('لم تتم المزامنة بعد')
    setActivationCode('')
    setUserName('')
    clearDraftUsername()
    setNotice('')
    setError('')
    setTab('home')
    setBusy(false)
  }

  async function submitActivation(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const cleanName = userName.trim()
    const cleanCode = activationCode.trim()
    setError('')
    if (!cleanName) {
      setError('اكتب اسم المستخدم.')
      return
    }
    if (!cleanCode) {
      setError('اكتب كود التفعيل.')
      return
    }
    setBusy(true)
    try {
      const linked = await activateDevice(activationCode, userName)
      setIdentity(linked)
      setUserName(linked.username ?? userName.trim())
      writeStoredSession(linked, linked.username ?? userName.trim())
      try { localStorage.setItem('wg-last-username', cleanName) } catch { /* ignore */ }
      setActivationCode('')
      clearDraftUsername()
      setNotice(`تم ربط الجهاز بفرع ${branchLabel(linked)}.`)
      await reload()
      if (navigator.onLine) void performSync(false, true)
    } catch (activationError) {
      const message = String((activationError as { message?: unknown })?.message ?? activationError)
      if (/invalid activation/i.test(message)) setError('كود التفعيل غير صحيح.')
      else if (/limit/i.test(message)) setError('تم الوصول إلى حد الأجهزة.')
      else setError(friendlyError(activationError))
    } finally {
      setBusy(false)
      setLoading(false)
    }
  }

  async function saveUserName(name: string) {
    const clean = name.trim()
    if (!clean) {
      setError('اكتب اسم المستخدم الأول.')
      return
    }
    if (!identity) return
    const nextIdentity: Identity = { ...identity, username: clean }
    setBusy(true)
    setError('')
    try {
      setIdentity(nextIdentity)
      setUserName(clean)
      await saveIdentity(nextIdentity)
      setNotice('تم حفظ اسم المستخدم في الجهاز.')
    } catch (saveError) {
      setError(`تعذر حفظ اسم المستخدم: ${friendlyError(saveError)}`)
    } finally {
      setBusy(false)
    }
  }

  async function finishLocalOperation(operation: QueuedOperation, message: string) {
    try {
      await enqueueOperation(operation)
      await reload()
      setNotice(message)
      setError('')
      setDialog(null)
      if (navigator.onLine && operation.ready) void performSync()
    } catch (operationError) {
      setError(`تعذر حفظ العملية محليًا: ${friendlyError(operationError)}`)
    }
  }

  async function createSession(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const activeShift = requireOpenShift()
    if (!activeShift) return
    const form = new FormData(event.currentTarget)
    const deviceIdText = String(form.get('device_id') ?? '').trim()
    const deviceId = Number(deviceIdText)
    const deviceName = String(form.get('device_name') ?? '').trim()
    const rate = Number(form.get('hourly_rate'))
    const customer = String(form.get('customer_name') ?? '').trim()
    if (!Number.isInteger(deviceId) || !deviceName || !Number.isFinite(rate) || rate <= 0) {
      setError('اكتب رقم الجهاز واسمه وسعر ساعة صحيحًا.')
      return
    }
    const sessionId = temporaryId()
    const tabId = temporaryId()
    const startedAt = offsetIso()
    const session = sessionSnapshot({
      id: sessionId,
      device_id: deviceId,
      hourly_rate: rate,
      started_at: startedAt,
      customer_name: customer,
      device_name_snapshot: deviceName,
      shift_id: Number(activeShift.id),
    })
    const deviceTab = deviceTabSnapshot({
      id: tabId,
      device_id: deviceId,
      session_id: sessionId,
      opened_at: startedAt,
      device_name_snapshot: deviceName,
    })
    const operation = createOperation('session_open', {
      device_id: deviceId,
      device_name_snapshot: deviceName,
      session_id: sessionId,
    }, [
      rowChange('sessions', session, 'insert'),
      rowChange('device_tabs', deviceTab, 'insert'),
    ])
    await finishLocalOperation(operation, 'تم فتح الجلسة وحفظها على الهاتف.')
  }

  async function bookRoom(values: { customerName: string; from: string }) {
    const room = bookingRoom
    if (!room || !identity) return
    setBookingError('')
    const today = new Date()
    const clock = new Date(`${today.toISOString().slice(0, 10)}T${values.from}:00`)
    const startedAt = offsetIso(Number.isNaN(clock.getTime()) ? today : clock)
    const operation = buildRoomBookingOperation({
      identity,
      roomId: room.id,
      roomName: room.name,
      customerName: values.customerName,
      startedAt,
      hourlyRate: room.hourlyRate,
      shiftId: openShift ? Number(openShift.id) : null,
    })
    await finishLocalOperation(operation, `تم حفظ حجز ${room.name} وسيُرسل عند الاتصال.`)
    setBookingRoom(null)
  }

  async function openTable(table: Record<string, unknown>) {
    const operation = buildTableOpenOperation(table, data.rows, identity)
    await finishLocalOperation(operation, operation.ready ? 'تم فتح الطاولة وسيُرسل الحفظ.' : operation.blocked_reason ?? 'تعذر فتح الطاولة.')
  }

  async function addTableItem(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!tableOrderTab) return
    const form = new FormData(event.currentTarget)
    const productId = String(form.get('product_id') ?? '')
    const quantity = Number(form.get('quantity') ?? 0)
    const product = productChoices(data).find((row) => String(row.id) === productId)
    if (!product) {
      setError('اختر صنفًا ظهر في المزامنة.')
      return
    }
    const operation = buildTableOrderOperation(tableOrderTab, product, quantity, data.rows, identity)
    await finishLocalOperation(operation, operation.ready ? 'تم حفظ الصنف على الطاولة.' : operation.blocked_reason ?? 'تعذر حفظ الصنف.')
    setTableOrderTab(null)
  }

  async function closeTable(tab: Record<string, unknown>) {
    const operation = buildTableCloseOperation(tab, data.rows, identity)
    if (!operation.ready) {
      setError(operation.blocked_reason ?? 'تعذر قفل الحساب.')
      return
    }
    const total = Number(operation.payload.total ?? 0)
    if (!window.confirm(`قفل حساب ${cafeTableLabel(tab)} بمبلغ ${formatMoney(total)}؟`)) return
    await finishLocalOperation(operation, 'تم قفل الحساب وسيُرسل عند الاتصال.')
  }

  async function addCustomer(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const operation = buildCustomerAddOperation(String(form.get('name') ?? ''))
    await finishLocalOperation(operation, operation.ready ? 'تم حفظ العميل.' : operation.blocked_reason ?? 'تعذر حفظ العميل.')
  }

  async function saveCredit(kind: 'credit_charge' | 'credit_payment', event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!creditCustomer) return
    const form = new FormData(event.currentTarget)
    const operation = buildCreditOperation(
      kind,
      { id: creditCustomer.id, name: creditCustomer.name },
      Number(form.get('amount') ?? 0),
      String(form.get('note') ?? ''),
      data.rows,
      identity,
    )
    await finishLocalOperation(operation, operation.ready ? 'تم حفظ حركة الآجل.' : operation.blocked_reason ?? 'تعذر حفظ حركة الآجل.')
    setCreditCustomer(null)
  }

  async function closeSession(session: Record<string, unknown>) {
    if (!requireOpenShift()) return
    const now = new Date()
    const endedAt = offsetIso(now)
    const charge = Math.round(billableCharge(session, minimumHour) * 100) / 100
    const updatedSession = { ...session, status: 'ended', ended_at: endedAt, charge, resumed_at: null }
    const changes = [rowChange('sessions', updatedSession, 'update')]
    const tabRow = entityRows(data, 'device_tabs').find(
      (row) => String(row.session_id) === String(session.id) && row.status === 'open',
    )
    if (tabRow) {
      changes.push(rowChange('device_tabs', {
        ...tabRow,
        status: 'closed',
        closed_at: endedAt,
      }, 'update'))
    }
    const operation = createOperation('session_close', {
      session_id: session.id,
      charge,
    }, changes)
    await finishLocalOperation(operation, `تم إغلاق الجلسة. التكلفة ${formatMoney(charge)}.`)
  }

  async function createOrder(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!requireOpenShift()) return
    const form = new FormData(event.currentTarget)
    const tabId = String(form.get('tab_id') ?? '')
    const productIdText = String(form.get('product_id') ?? '')
    const quantity = Math.floor(Number(form.get('quantity')))
    const typedName = String(form.get('product_name') ?? '').trim()
    const typedPrice = Number(form.get('unit_price'))
    const tab = activeTabs(data).find((row) => String(row.id) === tabId)
    if (!tab || quantity < 1) {
      setError('اختر جلسة مفتوحة واكتب كمية صحيحة.')
      return
    }
    const product = productChoices(data).find((row) => String(row.id) === productIdText)
    const productName = product ? String(product.name) : typedName
    const price = product ? asNumber(product.selling_price) : typedPrice
    if (!productName || !Number.isFinite(price) || price < 0) {
      setError('اختر منتجًا أو اكتب اسمه وسعره.')
      return
    }
    if (product && tracksStock(product) && asNumber(product.quantity) < quantity) {
      setError('الكمية المطلوبة أكبر من المخزون الظاهر في المزامنة.')
      return
    }
    const item = deviceTabItemSnapshot({
      id: temporaryId(),
      tab_id: asNumber(tab.id),
      product_id: product ? asNumber(product.id) : temporaryId(),
      product_name: productName,
      quantity,
      unit_price: price,
      cost_price: product ? asNumber(product.purchase_price) : 0,
    })
    const changes = [rowChange('device_tab_items', item, 'insert')]
    if (product && tracksStock(product)) {
      changes.push(rowChange('products', productQuantitySnapshot(
        product,
        asNumber(product.quantity) - quantity,
      ), 'update'))
    }
    const operation = createOperation('order_add', {
      tab_id: tab.id,
      item_id: item.id,
      product_name: productName,
      quantity,
      total: item.line_total,
    }, changes)
    await finishLocalOperation(operation, 'تمت إضافة الطلب.')
  }

  async function changeItemQuantity(item: Record<string, unknown>, delta: number) {
    if (!requireOpenShift()) return
    const oldQuantity = asNumber(item.quantity)
    const nextQuantity = oldQuantity + delta
    if (nextQuantity < 0) return
    const product = productChoices(data).find(
      (row) => String(row.id) === String(item.product_id),
    )
    if (product && tracksStock(product) && delta > 0 && asNumber(product.quantity) < delta) {
      setError('لا توجد كمية كافية في المخزون.')
      return
    }
    const changes = []
    if (nextQuantity === 0) {
      changes.push(rowChange('device_tab_items', item, 'delete'))
    } else {
      changes.push(rowChange('device_tab_items', {
        ...item,
        quantity: nextQuantity,
        line_total: Math.round(asNumber(item.unit_price) * nextQuantity * 100) / 100,
      }, 'update'))
    }
    if (product && tracksStock(product)) {
      changes.push(rowChange('products', productQuantitySnapshot(
        product,
        asNumber(product.quantity) - delta,
      ), 'update'))
    }
    const operation = createOperation('order_update', {
      item_id: item.id,
      quantity: nextQuantity,
    }, changes)
    await finishLocalOperation(operation, 'تم تحديث الطلب.')
  }

  async function cancelOrder(tabId: unknown) {
    if (!requireOpenShift()) return
    const items = tabItems(data, tabId)
    const changes = []
    const restoredQuantities = new Map<string, number>()
    for (const item of items) {
      changes.push(rowChange('device_tab_items', item, 'delete'))
      const productId = String(item.product_id)
      const product = productChoices(data).find((row) => String(row.id) === productId)
      if (product && tracksStock(product)) {
        restoredQuantities.set(
          productId,
          (restoredQuantities.get(productId) ?? 0) + asNumber(item.quantity),
        )
      }
    }
    for (const [productId, quantity] of restoredQuantities) {
      const product = productChoices(data).find((row) => String(row.id) === productId)
      if (product) {
        changes.push(rowChange('products', productQuantitySnapshot(
          product,
          asNumber(product.quantity) + quantity,
        ), 'update'))
      }
    }
    if (!changes.length) {
      setNotice('لا توجد عناصر لإلغائها.')
      return
    }
    const operation = createOperation('order_cancel', { tab_id: tabId }, changes)
    await finishLocalOperation(operation, 'تم إلغاء عناصر الطلب وإرجاع المخزون المحلي.')
  }

  async function saveFinancialAction(
    kind: 'payment' | 'expense_add' | 'balance_withdraw' | 'balance_add' | 'advance_add' | 'withdrawal_add',
    event: FormEvent<HTMLFormElement>,
  ) {
    event.preventDefault()
    if (!requireOpenShift()) return
    const form = new FormData(event.currentTarget)
    const amount = Number(form.get('amount'))
    if (kind !== 'withdrawal_add' && (!Number.isFinite(amount) || amount <= 0)) {
      setError('اكتب مبلغًا أكبر من صفر.')
      return
    }
    const payload: Record<string, unknown> = {
      amount: Number.isFinite(amount) ? amount : 0,
      note: String(form.get('note') ?? '').trim(),
      payment_method: String(form.get('payment_method') ?? ''),
      target_type: String(form.get('target_type') ?? 'session'),
      target_id: String(form.get('target_id') ?? ''),
      product_id: String(form.get('product_id') ?? ''),
      quantity: Number(form.get('quantity') ?? 0),
    }
    const operation = buildFinancialOperation(kind, payload, data.rows, identity)
    const message = operation.ready
      ? (kind === 'payment' ? 'تم حفظ التحصيل وسيُرسل للسحابة.'
        : kind === 'expense_add' ? 'تم حفظ المصروف وسيُرسل للسحابة.'
        : kind === 'balance_withdraw' ? 'تم حفظ السحب وسيُرسل للسحابة.'
        : kind === 'balance_add' ? 'تم حفظ الإضافة وسيُرسل للسحابة.'
        : kind === 'advance_add' ? 'تم حفظ السلفة وسيُرسل للسحابة.'
        : 'تم حفظ سحب الصنف وسيُرسل للسحابة.')
      : `حُفظ محليًا كعملية منتظرة: ${operation.blocked_reason ?? 'بانتظار بيانات الوردية.'}`
    await finishLocalOperation(operation, message)
    if (operation.ready && kind !== 'payment' && kind !== 'withdrawal_add') {
      const cash = { amount, note: String(payload.note ?? ''), at: Date.now() }
      setLastCash(cash)
      void setMeta('last_cash_action', cash)
    }
  }

  async function undoLastCashAction() {
    if (!lastCash || Date.now() - lastCash.at > 5 * 60_000) {
      setLastCash(null)
      void setMeta('last_cash_action', null)
      return
    }
    if (!requireOpenShift()) return
    const operation = buildFinancialOperation('balance_add', {
      amount: lastCash.amount,
      note: `تراجع عن آخر حركة: ${lastCash.note || 'بدون ملاحظة'}`,
    }, data.rows, identity)
    await finishLocalOperation(operation, operation.ready
      ? 'تم تسجيل حركة عكسية. الحركة الأصلية باقية في السجل.'
      : operation.blocked_reason ?? 'تعذر تسجيل التراجع.')
    setLastCash(null)
    void setMeta('last_cash_action', null)
  }

  async function retryOperation(operation: QueuedOperation) {
    setBusy(true)
    setError('')
    try {
      const rebuilt = rebuildFinancialOperation(operation, data.rows, identity)
      const prepared = operation.kind === 'payment' || operation.kind === 'expense_add'
        || operation.kind === 'balance_withdraw' || operation.kind === 'balance_add'
        || operation.kind === 'advance_add' || operation.kind === 'withdrawal_add'
        ? rebuilt
        : { ...operation, last_error: undefined }
      if (prepared.ready) {
        await updateQueuedOperation(prepared)
        setNotice('تم تجهيز العملية وسيُرسل الآن.')
        await reload()
        void performSync()
      } else {
        await updateQueuedOperation(prepared)
        setError(prepared.blocked_reason ?? 'العملية لا تزال بانتظار بيانات الوردية.')
        await reload()
        setBusy(false)
      }
    } catch (retryError) {
      setError(`تعذرت إعادة المحاولة: ${friendlyError(retryError)}`)
      setBusy(false)
    }
  }

  function updateDisplay(key: 'font_scale' | 'dark_mode', value: number | boolean) {
    // العرض يتغيّر فورًا؛ الحفظ في الخلفية عشان ما يعلّقش الواجهة ورا قاعدة البيانات.
    if (key === 'font_scale') setFontScale(Number(value))
    else setDarkMode(Boolean(value))
    void saveSyncMetrics({ [key]: value }).catch(() => {})
  }

  async function saveBranchLocation(value: string) {
    const clean = value.trim().slice(0, 60)
    await setMeta('branch_location', clean)
    setBranchLocation(clean)
    setNotice(clean ? 'تم حفظ موقع الفرع.' : 'تم مسح موقع الفرع.')
  }

  if (loading) {
    return (
      <main className="splash-screen" aria-live="polite">
        <div className="splash-scene">
          <span className="splash-shape splash-square splash-square-a" aria-hidden="true" />
          <span className="splash-shape splash-square splash-square-b" aria-hidden="true" />
          <span className="splash-shape splash-square splash-square-c" aria-hidden="true" />
          <span className="splash-shape splash-circle splash-circle-a" aria-hidden="true" />
          <span className="splash-shape splash-circle splash-circle-b" aria-hidden="true" />
          <span className="splash-shape splash-circle splash-circle-c" aria-hidden="true" />
          <svg className="splash-shape splash-triangle splash-triangle-a" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M4 3 L20 12 L4 21 Z" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinejoin="round" />
          </svg>
          <svg className="splash-shape splash-triangle splash-triangle-b" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M4 3 L20 12 L4 21 Z" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinejoin="round" />
          </svg>
          <svg className="splash-controller" viewBox="90 230 844 540" role="presentation" aria-hidden="true">
            <path d="M 250 330 C 218 390 176 450 156 500 C 136 550 121 592 121 640 C 121 708 150 746 196 746 C 238 746 272 706 296 664 C 318 632 344 620 372 620 L 652 620 C 680 620 706 632 728 664 C 752 706 786 746 828 746 C 874 746 903 708 903 640 C 903 592 888 550 868 500 C 848 450 806 390 774 330 C 780 292 762 262 736 262 L 652 262 C 626 262 616 284 614 306 L 410 306 C 408 284 398 262 372 262 L 288 262 C 262 262 244 292 250 330 Z" />
          </svg>
          <span className="splash-line" aria-hidden="true"><span /><span /><span /></span>
          <div className="splash-copy">
            <h1 className="splash-title">WE Gaming</h1>
            <p className="splash-subtitle" dir="rtl">نظام إدارة الكافيه والصالات</p>
          </div>
        </div>
        <span className="sr-only">جارٍ تجهيز WE Gaming…</span>
      </main>
    )
  }

  if (!mode) {
    return <ModeScreen onChoose={(next) => {
      saveMode(next)
      setMode(next)
    }} />
  }

  if (mode === 'customer') {
    return <CustomerApp onExit={() => {
      clearMode()
      setMode(null)
    }} />
  }

  if (!identity) {
    return (
      <main className="login-screen">
        <button type="button" className="customer-entry-button" onClick={() => {
          saveMode('customer')
          setMode('customer')
        }}>
          احجز أوضة كعميل
        </button>
        <section className="login-card">
          <img src={`${import.meta.env.BASE_URL}logo.svg`} className="brand-logo login-logo" alt="شعار WE Gaming" />
          <p className="eyebrow">إدارة مراكز الألعاب</p>
          <h1>WE Gaming</h1>
          <button type="button" className="back-link" onClick={() => { clearMode(); setMode(null) }}>
            <ArrowRight size={15} /> رجوع لاختيار الوضع
          </button>
          <p className="muted login-copy">اربط جهازك باسمك وكود الفرع للبدء. يمكنك فتح التطبيق دون إنترنت بعد الربط.</p>
          <form onSubmit={submitActivation} className="stack-form">
            <label htmlFor="user-name">اسم المستخدم</label>
            <input
              id="user-name"
              name="user_name"
              value={userName}
              onChange={(event) => {
                setUserName(event.target.value)
                writeDraftUsername(event.target.value)
              }}
              autoComplete="name"
              maxLength={40}
              required
              placeholder="مثال: حسام"
            />
            <label htmlFor="activation-code">كود التفعيل</label>
            <input
              ref={activationCodeRef}
              id="activation-code"
              name="activation_code"
              value={activationCode}
              onChange={(event) => {
                setActivationCode(event.target.value)
              }}
              autoComplete="off"
              required
              dir="ltr"
              placeholder="XXXX-XXXX"
            />
            <button
              type="submit"
              className="primary-button full-button"
              disabled={busy || !supabaseReady() || !userName.trim() || !activationCode.trim()}
            >
              {busy ? <><span className="mini-spinner" /> جارٍ الربط</> : 'ربط'}
            </button>
          </form>
          {!supabaseReady() && <p className="inline-error">إعدادات Supabase غير موجودة. راجع ملف .env.local.</p>}
          {error && <p className="inline-error" role="alert">{error}</p>}
          {notice && <p className="inline-success" role="status">{notice}</p>}
          <p className="developer-credit">Developed by Hossam Eldenary</p>
        </section>
      </main>
    )
  }

  return (
    <main className="app-shell" data-build={BUILD_ID}>
      <header className="topbar">
        <div className="topbar-row">
          <div className="brand-lockup">
            <img src={`${import.meta.env.BASE_URL}logo.svg`} className="brand-logo" alt="" />
            <div>
              <strong>WE Gaming</strong>
              <span>الفرع: {branchLabel(identity, branchLocation)}</span>
              {openShift && (
                <span className="brand-worker">الموظف: {shiftOwner(openShift)}</span>
              )}
            </div>
          </div>
          <div className={`connection-pill ${presence.online ? 'is-online' : 'is-offline'}`} title={connectionText}>
            <span className="status-dot" />
            <span>{presence.online ? 'متصل' : 'غير متصل'}</span>
          </div>
        </div>
        <div className="welcome-bar" role="status" aria-label={`مرحبًا ${greetingName}`}>
          <span className="welcome-avatar" aria-hidden="true">{greetingInitial}</span>
          <span className="welcome-copy">
            <span className="welcome-hello">{welcome.text}</span>
            <strong className="welcome-name">{greetingName}</strong>
          </span>
          <span className="welcome-badge">{normalizeRole(identity.role)}</span>
        </div>
        <div className={`shift-strip ${openShift ? 'is-open' : 'is-closed'}`} role="status">
          <Users size={15} />
          {openShift ? (
            <span>
              وردية <b>{shiftOwner(openShift)}</b>
              <span className="shift-meta">فتح {formatClock(openShift.opened_at)} · محصّل {formatMoney(shift.collected)}</span>
            </span>
          ) : (
            <span>لا توجد وردية مفتوحة — {SHIFT_REQUIRED} قبل أي عملية</span>
          )}
        </div>
      </header>

      {mode === 'owner' && (
        <p className={`desktop-line ${presence.online ? 'is-online' : 'is-offline'}`}>
          <span className={presence.online ? 'dot-online' : 'dot-offline'} />
          {presence.online
            ? 'الديسكتوب متصل دلوقتي'
            : presence.lastSeenAt ? `الديسكتوب غير متصل — آخر ظهور ${formatTime(presence.lastSeenAt)}` : 'الديسكتوب غير متصل — مفيش نبضة لسه'}
        </p>
      )}

      {pendingBookings.length > 0 && (
        <div className="booking-admin-banner" role="status">
          <CalendarClock size={18} />
          <span>فيه <b>{pendingBookings.length}</b> طلب حجز منتظر الموافقة.</span>
          {('Notification' in window) && Notification.permission !== 'granted' && (
            <button type="button" onClick={() => void Notification.requestPermission()}>تشغيل الإشعارات</button>
          )}
          <button type="button" className="banner-dismiss" onClick={() => setBookingMuted(true)} aria-label="كتم التنبيه">
            <X size={15} />
          </button>
        </div>
      )}

      <section className="page-content">
        {error && <div className="notice notice-error" role="alert">{error}<button onClick={() => setError('')} aria-label="إغلاق"><X size={16} /></button></div>}
        {notice && <div className="notice notice-success" role="status">{notice}<button onClick={() => setNotice('')} aria-label="إغلاق"><X size={16} /></button></div>}
        {tab === 'home' && (
          <HomeScreen
            data={data}
            shift={shift}
            openShift={openShift}
            summary={summary}
            connected={connected}
            connectionText={connectionText}
            presence={presence}
            pendingCount={pendingCount}
            busy={busy}
            lastCash={lastCash}
            minimumHour={minimumHour}
            sessionAlerts={sessionAlerts}
            stockAlerts={stockAlerts}
            dailySummary={dailySummary}
            onUndo={() => void undoLastCashAction()}
            onSync={() => void performSync(false, true, true)}
            onOpen={setDialog}
            onArea={(next) => {
              setArea(next)
              setTab('sessions')
            }}
          />
        )}
        {tab === 'sessions' && (
          <SessionsScreen
            data={data}
            area={area}
            shiftReady={shiftReady}
            within={withinShift(openShift)}
            onArea={setArea}
            onOpen={() => setDialog('session')}
            onClose={(row) => void closeSession(row)}
            rooms={rooms}
            readOnlyNote="الأوض بتتضاف وتتعدل من برنامج الكمبيوتر بس. التعديل من هنا مقفول."
            onBook={(room) => {
              setBookingError('')
              setBookingRoom(room)
              setDialog('booking')
            }}
            onOpenTable={(table) => void openTable(table)}
            onAddTableItem={(tab) => {
              setTableOrderTab(tab)
              setDialog('table_order')
            }}
            onCloseTable={(tab) => void closeTable(tab)}
          />
        )}
        {tab === 'orders' && (
          <OrdersScreen
            data={data}
            shiftReady={shiftReady}
            onAdd={() => setDialog('order')}
            onCancel={(id) => void cancelOrder(id)}
            onChange={(item, delta) => void changeItemQuantity(item, delta)}
          />
        )}
        {tab === 'payments' && (
          <PaymentsScreen
            data={data}
            shiftReady={shiftReady}
            onOpen={setDialog}
            onAddCustomer={() => setDialog('customer_add')}
            onCredit={(customer, kind) => {
              setCreditCustomer(customer)
              setDialog(kind)
            }}
          />
        )}
        {tab === 'inventory' && <InventoryScreen data={data} />}
        {tab === 'reports' && (
          <ReportsScreen
            data={data}
            day={day}
            week={week}
            shiftReady={shiftReady}
            onOpen={setDialog}
          />
        )}
        {tab === 'settings' && (
          <SettingsScreen
            identity={identity}
            openShift={openShift}
            summary={summary}
            pendingCount={pendingCount}
            busy={busy}
            connectionText={connectionText}
            fontScale={fontScale}
            darkMode={darkMode}
            minimumHour={minimumHour}
            onMinimumHour={(value) => {
              setMinimumHour(value)
              void saveSyncMetrics({ minimum_hour_enabled: value }).catch(() => {})
            }}
            sessionAlerts={sessionAlerts}
            onSessionAlerts={(value) => { setSessionAlerts(value); localStorage.setItem('wg-session-alerts', value ? 'on' : 'off') }}
            stockAlerts={stockAlerts}
            onStockAlerts={(value) => { setStockAlerts(value); localStorage.setItem('wg-stock-alerts', value ? 'on' : 'off') }}
            dailySummary={dailySummary}
            onDailySummary={(value) => { setDailySummary(value); localStorage.setItem('wg-daily-summary-enabled', value ? 'on' : 'off') }}
            branchLocation={branchLocation}
            syncedSettings={syncedSettings}
            userName={userName}
            onSync={() => void performSync(false, true, true)}
            onTest={() => void performSync(true, false, true)}
            onSaveUserName={(value) => void saveUserName(value)}
            onFontScale={(value) => void updateDisplay('font_scale', value)}
            onDarkMode={(value) => void updateDisplay('dark_mode', value)}
            onSaveBranchLocation={(value) => void saveBranchLocation(value)}
            onOpenQueue={() => setDialog('queue')}
            onSignOut={() => void signOutDevice()}
          />
        )}
      </section>

      <nav className="bottom-nav" aria-label="التنقل الرئيسي">
        {TABS.map(({ id, label, icon: Icon }) => (
          <button key={id} className={`nav-item ${tab === id ? 'selected' : ''}`} onClick={() => setTab(id)}>
            <Icon size={20} strokeWidth={tab === id ? 2.5 : 1.8} />
            <span>{label}</span>
          </button>
        ))}
      </nav>

      {dialog && (
        <DialogShell title={dialogTitle(dialog)} onClose={() => setDialog(null)}>
          {dialog === 'session' && (
            <SessionForm data={data} shiftReady={shiftReady} onSubmit={(event) => void createSession(event)} />
          )}
          {dialog === 'order' && (
            <OrderForm data={data} shiftReady={shiftReady} onSubmit={(event) => void createOrder(event)} />
          )}
          {dialog === 'payment' && (
            <FinancialForm
              mode="payment"
              data={data}
              shiftReady={shiftReady}
              onSubmit={(event) => void saveFinancialAction('payment', event)}
            />
          )}
          {dialog === 'expense' && (
            <FinancialForm
              mode="expense"
              data={data}
              shiftReady={shiftReady}
              onSubmit={(event) => void saveFinancialAction('expense_add', event)}
            />
          )}
          {dialog === 'advance' && (
            <FinancialForm
              mode="advance"
              data={data}
              shiftReady={shiftReady}
              onSubmit={(event) => void saveFinancialAction('advance_add', event)}
            />
          )}
          {dialog === 'withdrawal' && (
            <FinancialForm
              mode="withdrawal"
              data={data}
              shiftReady={shiftReady}
              onSubmit={(event) => void saveFinancialAction('withdrawal_add', event)}
            />
          )}
          {dialog === 'balance_add' && (
            <FinancialForm
              mode="balance_add"
              data={data}
              shiftReady={shiftReady}
              onSubmit={(event) => void saveFinancialAction('balance_add', event)}
            />
          )}
          {dialog === 'balance_withdraw' && (
            <FinancialForm
              mode="balance_withdraw"
              data={data}
              shiftReady={shiftReady}
              onSubmit={(event) => void saveFinancialAction('balance_withdraw', event)}
            />
          )}
          {dialog === 'booking' && bookingRoom && (
            <BookingForm
              room={bookingRoom}
              busy={busy}
              errorText={bookingError}
              onSubmit={(values) => void bookRoom(values)}
            />
          )}
          {dialog === 'table_order' && tableOrderTab && (
            <TableOrderForm
              data={data}
              tab={tableOrderTab}
              onSubmit={(event) => void addTableItem(event)}
            />
          )}
          {dialog === 'customer_add' && (
            <form className="stack-form" onSubmit={(event) => void addCustomer(event)}>
              <label htmlFor="customer-name">اسم العميل</label>
              <input id="customer-name" name="name" required maxLength={80} placeholder="اسم العميل" />
              <button className="primary-button full-button" type="submit">
                <UserPlus size={18} /> حفظ العميل
              </button>
            </form>
          )}
          {(dialog === 'credit_charge' || dialog === 'credit_payment') && creditCustomer && (
            <form className="stack-form" onSubmit={(event) => void saveCredit(dialog, event)}>
              <p className="form-note">
                العميل: {creditCustomer.name} · الرصيد {formatMoney(creditCustomer.balance)}
              </p>
              <label htmlFor="credit-amount">المبلغ</label>
              <input id="credit-amount" name="amount" type="number" min="0.01" step="0.01" required />
              <label htmlFor="credit-note">ملاحظة (اختياري)</label>
              <input id="credit-note" name="note" maxLength={120} />
              <button className="primary-button full-button" type="submit">
                <CreditCard size={18} /> حفظ الحركة
              </button>
            </form>
          )}
          {dialog === 'queue' && (
            <QueueScreen
              queued={data.queued}
              busy={busy}
              onRetry={(operation) => void retryOperation(operation)}
              onSync={() => void performSync(false, true, true)}
            />
          )}
        </DialogShell>
      )}
    </main>
  )
}

function dialogTitle(dialog: Dialog): string {
  if (dialog === 'session') return 'فتح جلسة'
  if (dialog === 'booking') return 'حجز أوضة'
  if (dialog === 'order') return 'طلب جديد'
  if (dialog === 'payment') return 'تحصيل دفعة'
  if (dialog === 'advance') return 'سلفة'
  if (dialog === 'withdrawal') return 'سحب صنف'
  if (dialog === 'balance_add') return 'إضافة للرصيد'
  if (dialog === 'balance_withdraw') return 'سحب من الرصيد'
  if (dialog === 'queue') return 'طابور العمليات'
  if (dialog === 'table_order') return 'إضافة صنف للطاولة'
  if (dialog === 'customer_add') return 'عميل جديد'
  if (dialog === 'credit_charge') return 'تسجيل آجل'
  if (dialog === 'credit_payment') return 'تسديد آجل'
  return 'إضافة مصروف'
}

function PageHeading({ title, subtitle, action }: { title: string; subtitle: string; action?: ReactNode }) {
  return (
    <div className="page-heading">
      <div>
        <h1>{title}</h1>
        <p>{subtitle}</p>
      </div>
      {action}
    </div>
  )
}

function Segmented<T extends string>({
  value, options, onChange,
}: {
  value: T
  options: { id: T; label: string; count?: number }[]
  onChange: (id: T) => void
}) {
  return (
    <div className="segmented" role="tablist">
      {options.map((option) => (
        <button
          key={option.id}
          type="button"
          role="tab"
          aria-selected={value === option.id}
          className={`segment ${value === option.id ? 'is-selected' : ''}`}
          onClick={() => onChange(option.id)}
        >
          {option.label}
          {option.count !== undefined && <b>{formatNumber(option.count, 0)}</b>}
        </button>
      ))}
    </div>
  )
}

function HomeScreen({
  data, shift, openShift, summary, connected, connectionText, presence, pendingCount, busy, lastCash, minimumHour,
  sessionAlerts, stockAlerts, dailySummary, onUndo, onSync, onOpen, onArea,
}: {
  data: ViewData
  shift: Summary
  openShift: Record<string, unknown> | null
  summary: SyncSummary | null
  connected: boolean
  connectionText: string
  presence: DesktopPresence
  pendingCount: number
  busy: boolean
  lastCash: { amount: number; note: string; at: number } | null
  minimumHour: boolean
  sessionAlerts: boolean
  stockAlerts: boolean
  dailySummary: boolean
  onUndo: () => void
  onSync: () => void
  onOpen: (dialog: Dialog) => void
  onArea: (area: Area) => void
}) {
  const shiftReady = openShift !== null
  const canUndo = Boolean(lastCash && Date.now() - lastCash.at <= 5 * 60_000)
  const longOpen = entityRows(data, 'sessions').filter(isOpenSession)
    .filter((row) => elapsedSeconds(row) > 2 * 3600)
  const lowStock = entityRows(data, 'products')
    .filter((row) => tracksStock(row) && asNumber(row.quantity) <= 5)
  const [showDaily, setShowDaily] = useState(() => {
    try { return localStorage.getItem('wg-daily-summary') !== new Date().toDateString() } catch { return true }
  })
  const yesterday = new Date(); yesterday.setDate(yesterday.getDate() - 1)
  const yesterdayText = yesterday.toDateString()
  const yesterdaySales = entityRows(data, 'sales').filter((row) => new Date(String(row.created_at ?? '')).toDateString() === yesterdayText)
  const yesterdayMoves = entityRows(data, 'cash_movements').filter((row) => new Date(String(row.created_at ?? '')).toDateString() === yesterdayText)
  const yesterdaySessions = entityRows(data, 'sessions').filter((row) => new Date(String(row.ended_at ?? row.started_at ?? '')).toDateString() === yesterdayText)
  const yesterdaySummary = {
    sales: yesterdaySales.reduce((sum, row) => sum + asNumber(row.paid_amount), 0),
    expenses: yesterdayMoves.filter((row) => row.kind === 'out').reduce((sum, row) => sum + asNumber(row.amount), 0),
    advances: yesterdayMoves.filter((row) => row.kind === 'withdraw').reduce((sum, row) => sum + asNumber(row.amount), 0),
    sessions: yesterdaySessions.length,
  }
  const lastSync = summary?.last_sync_at || summary?.last_pull_at || summary?.last_push_at
  const openSessions = entityRows(data, 'sessions').filter(isOpenSession)
    .sort((left, right) => String(right.started_at ?? '').localeCompare(String(left.started_at ?? '')))
  const openCafe = cafeTabs(data)
    .sort((left, right) => String(right.opened_at ?? '').localeCompare(String(left.opened_at ?? '')))
  return (
    <>
      <PageHeading title="أهلًا بيك" subtitle="الصالة والكافيه والتقارير في شاشة واحدة" />
      <section className={`status-card ${connected ? 'status-card-online' : ''}`}>
        <div className="status-card-top">
          <div className="status-orb">{connected ? <Wifi size={20} /> : <WifiOff size={20} />}</div>
          <div className="status-copy">
            <strong>{connected ? 'متصل' : 'غير متصل'}</strong>
            <span>{connectionText}</span>
          </div>
          <button className="icon-button sync-button" onClick={onSync} disabled={busy} aria-label="مزامنة الآن" title="مزامنة حقيقية مع السحابة">
            <RefreshCw size={18} className={busy ? 'spin' : ''} />
          </button>
        </div>
        <div className="status-card-bottom">
          <span>آخر مزامنة: {formatTime(lastSync)}</span>
          <button type="button" className="queue-link" onClick={() => onOpen('queue')}>
            منتظر: <b>{formatNumber(pendingCount, 0)}</b>
          </button>
        </div>
        {summary?.warning && <p className="blocked-hint">{summary.warning}</p>}
        <div className="desktop-presence">
          <span className={presence.online ? 'dot-online' : 'dot-offline'} />
          {presence.online
            ? 'الكمبيوتر: متصل الآن'
            : presence.lastSeenAt
              ? `الكمبيوتر: غير متصل — آخر ظهور ${formatTime(presence.lastSeenAt)}`
              : 'الكمبيوتر: غير متصل — مفيش نبضة لسه'}
        </div>
        {pendingCount > 0 && (
          <div className="sync-warning-strip">
            <b>فيه {formatNumber(pendingCount, 0)} حركة لسه ماوصلتش للسحابة</b>
            <button type="button" onClick={() => onOpen('queue')}>عرض الطابور</button>
          </div>
        )}
      </section>

      {sessionAlerts && longOpen.length > 0 && (
        <section className="alert-card alert-danger">
          <div><b>جلسات مفتوحة أكتر من ساعتين</b><span>{longOpen.map(hallDeviceLabel).join(' · ')}</span></div>
        </section>
      )}
      {stockAlerts && lowStock.length > 0 && (
        <section className="alert-card alert-stock">
          <div><b>مخزون قرب يخلص</b><span>{lowStock.map((row) => `${String(row.name ?? 'صنف')} (${formatNumber(asNumber(row.quantity), 0)})`).join(' · ')}</span></div>
        </section>
      )}
      {canUndo && lastCash && (
        <section className="undo-card">
          <div><b>آخر حركة: {formatMoney(lastCash.amount)}</b><span>{lastCash.note || 'بدون ملاحظة'} · متاح 5 دقايق</span></div>
          <button type="button" className="outline-button" onClick={onUndo}>تراجع</button>
        </section>
      )}

      {showDaily && dailySummary && (
        <section className="daily-summary">
          <div className="daily-summary-head"><b>ملخص أمس</b><button type="button" onClick={() => { setShowDaily(false); localStorage.setItem('wg-daily-summary', new Date().toDateString()) }}><X size={14} /></button></div>
          <div className="daily-summary-grid">
            <span><small>المبيعات</small><strong>{formatMoney(yesterdaySummary.sales)}</strong></span>
            <span><small>المصروفات</small><strong>{formatMoney(yesterdaySummary.expenses)}</strong></span>
            <span><small>السلف</small><strong>{formatMoney(yesterdaySummary.advances)}</strong></span>
            <span><small>الجلسات</small><strong>{formatNumber(yesterdaySummary.sessions, 0)}</strong></span>
          </div>
        </section>
      )}

      <div className="section-title-row">
        <h2>الصالة والكافيه</h2>
        <span className="date-chip">الآن</span>
      </div>
      <div className="area-grid">
        <button type="button" className="area-card area-hall" onClick={() => onArea('hall')}>
          <span className="area-head">
            <span className="area-icon"><Gamepad2 size={18} /></span>
            <b>الصالة</b>
          </span>
          <strong>{formatNumber(openSessions.length, 0)} جلسة مفتوحة</strong>
          <span className="area-sub">قيمة جلسات الوردية {formatMoney(shift.hallValue)}</span>
          <span className="area-link">عرض التفاصيل <ChevronLeft size={14} /></span>
        </button>
        <button type="button" className="area-card area-cafe" onClick={() => onArea('cafe')}>
          <span className="area-head">
            <span className="area-icon"><Table2 size={18} /></span>
            <b>الكافيه</b>
          </span>
          <strong>{formatNumber(openCafe.length, 0)} طاولة مفتوحة</strong>
          <span className="area-sub">مبيعات الوردية {formatMoney(shift.cafeValue)}</span>
          <span className="area-link">عرض التفاصيل <ChevronLeft size={14} /></span>
        </button>
      </div>

      <div className="section-title-row">
        <h2>أرقام الوردية</h2>
        <span className="date-chip">
          {openShift ? `فتح ${formatClock(openShift.opened_at)}` : 'بدون وردية'}
        </span>
      </div>
      {!shiftReady && <p className="blocked-hint">{SHIFT_REQUIRED} من الكمبيوتر عشان الأرقام والعمليات تبدأ من الصفر.</p>}
      <div className="metrics-grid">
        <MetricCard icon={<Gamepad2 />} label="قيمة جلسات الصالة" value={formatMoney(shift.hallValue)} accent="blue" />
        <MetricCard icon={<Table2 />} label="مبيعات الكافيه" value={formatMoney(shift.cafeValue)} accent="cyan" />
        <MetricCard icon={<Wallet />} label="المحصّل في الوردية" value={formatMoney(shift.collected)} accent="green" />
        <MetricCard icon={<ArrowDownLeft />} label="مصروفات الوردية" value={formatMoney(shift.expenses)} accent="orange" />
        <MetricCard icon={<Coins />} label="صافي الوردية" value={formatMoney(shift.net)} accent="violet" />
        <MetricCard icon={<Timer />} label="جلسات منتهية" value={formatNumber(shift.sessionsEnded, 0)} accent="blue" />
      </div>

      <div className="section-title-row"><h2>إجراءات سريعة</h2></div>
      <div className="quick-actions">
        <QuickAction icon={<Plus />} label="فتح جلسة" onClick={() => onOpen('session')} disabled={!shiftReady} />
        <QuickAction icon={<Package />} label="طلب جديد" onClick={() => onOpen('order')} disabled={!shiftReady} />
        <QuickAction icon={<CircleDollarSign />} label="تحصيل" onClick={() => onOpen('payment')} disabled={!shiftReady} />
        <QuickAction icon={<ArrowDownLeft />} label="مصروف" onClick={() => onOpen('expense')} disabled={!shiftReady} />
      </div>
      {openSessions.length > 0 && (
        <section className="card recent-card">
          <div className="card-heading"><h2>مفتوح الآن في الصالة</h2><span>{formatNumber(openSessions.length, 0)}</span></div>
          <div className="mini-list">
            {openSessions.slice(0, 4).map((session) => {
              const orders = sessionTabTotal(data.rows, session.id)
              return (
                <button type="button" className="mini-row" key={String(session.id)} onClick={() => onArea('hall')}>
                  <span className="mini-avatar"><Gamepad2 size={16} /></span>
                  <span className="mini-main">
                    <strong>{hallDeviceLabel(session)}</strong>
                    <span>{session.status === 'paused' ? 'متوقفة مؤقتًا' : `بدأت ${formatTime(String(session.started_at ?? ''))}`}</span>
                  </span>
                  <span className="mini-value">
                    <b>{formatMoney(billableCharge(session, minimumHour) + orders)}</b>
                    <span><Clock3 size={12} /> {elapsedLabel(elapsedSeconds(session))}</span>
                  </span>
                </button>
              )
            })}
          </div>
        </section>
      )}
      {openCafe.length > 0 && (
        <section className="card recent-card">
          <div className="card-heading"><h2>طاولات الكافيه المفتوحة</h2><span>{formatNumber(openCafe.length, 0)}</span></div>
          <div className="mini-list">
            {openCafe.slice(0, 4).map((tab) => {
              const items = itemsOfTab(data.rows, 'table_tab_items', tab.id)
              return (
                <button type="button" className="mini-row" key={String(tab.id)} onClick={() => onArea('cafe')}>
                  <span className="mini-avatar mini-avatar-cafe"><Table2 size={16} /></span>
                  <span className="mini-main">
                    <strong>{cafeTableLabel(tab)}</strong>
                    <span>{formatNumber(items.length, 0)} عنصر · فتحت {formatTime(String(tab.opened_at ?? ''))}</span>
                  </span>
                  <span className="mini-value"><b>{formatMoney(cafeTabTotal(data.rows, tab.id))}</b><span>حساب الطاولة</span></span>
                </button>
              )
            })}
          </div>
        </section>
      )}
      {data.events.length > 0 && (
        <section className="card recent-card">
          <div className="card-heading"><h2>آخر الحركات</h2><span>{data.events.length}</span></div>
          {data.events.slice(0, 3).map((event) => <EventLine key={event.id} event={event} />)}
        </section>
      )}
      <FinanceActivity data={data} kind="payment" title="تحصيلات الوردية" within={withinShift(openShift)} />
      <FinanceActivity data={data} kind="expense_add" title="مصروفات الوردية" within={withinShift(openShift)} />
    </>
  )
}

function MetricCard({ icon, label, value, accent }: {
  icon: ReactNode; label: string; value: string; accent: string
}) {
  return (
    <article className={`metric-card accent-${accent}`}>
      <span className="metric-icon">{icon}</span>
      <span className="metric-label">{label}</span>
      <strong>{value}</strong>
    </article>
  )
}

function QuickAction({
  icon, label, onClick, disabled = false,
}: { icon: ReactNode; label: string; onClick: () => void; disabled?: boolean }) {
  return (
    <button className="quick-action" onClick={onClick} disabled={disabled} title={disabled ? SHIFT_REQUIRED : undefined}>
      <span>{icon}</span>{label}
    </button>
  )
}

function SessionsScreen({
  data, area, shiftReady, within, onArea, onOpen, onClose, rooms, onBook, readOnlyNote,
  onOpenTable, onAddTableItem, onCloseTable,
}: {
  data: ViewData
  area: Area
  shiftReady: boolean
  within: (value: unknown) => boolean
  onArea: (area: Area) => void
  onOpen: () => void
  onClose: (row: Record<string, unknown>) => void
  rooms: Room[]
  onBook: (room: Room) => void
  readOnlyNote: string
  onOpenTable: (table: Record<string, unknown>) => void
  onAddTableItem: (tab: Record<string, unknown>) => void
  onCloseTable: (tab: Record<string, unknown>) => void
}) {
  const cafeTables = entityRows(data, 'cafe_tables')
    .sort((left, right) => asNumber(left.sort_order) - asNumber(right.sort_order))
  const sessions = entityRows(data, 'sessions').filter(isOpenSession)
    .sort((left, right) => String(right.started_at ?? '').localeCompare(String(left.started_at ?? '')))
  const endedToday = entityRows(data, 'sessions')
    .filter((row) => !isOpenSession(row) && within(row.ended_at))
    .sort((left, right) => String(right.ended_at ?? '').localeCompare(String(left.ended_at ?? '')))
  const openCafe = cafeTabs(data)
    .sort((left, right) => String(right.opened_at ?? '').localeCompare(String(left.opened_at ?? '')))
  const closedCafe = entityRows(data, 'table_tabs')
    .filter((row) => row.status === 'closed' && within(row.closed_at))
    .sort((left, right) => String(right.closed_at ?? '').localeCompare(String(left.closed_at ?? '')))
  return (
    <>
      <PageHeading
        title="الجلسات"
        subtitle={area === 'hall'
          ? `${formatNumber(sessions.length, 0)} جلسة صالة مفتوحة`
          : `${formatNumber(openCafe.length, 0)} طاولة كافيه مفتوحة`}
        action={<button className="primary-button compact-button" onClick={onOpen} disabled={!shiftReady}><Plus size={16} /> جلسة جديدة</button>}
      />
      {!shiftReady && <p className="blocked-hint">{SHIFT_REQUIRED} قبل فتح أو إغلاق أي جلسة.</p>}
      <Segmented
        value={area}
        onChange={onArea}
        options={[
          { id: 'hall', label: 'الصالة', count: sessions.length },
          { id: 'cafe', label: 'الكافيه', count: openCafe.length },
        ]}
      />
      {area === 'hall' ? (
        <>
          <section className="rooms-block">
            <div className="section-title-row">
              <h2>الأوض</h2>
            </div>
            <p className="form-note">{readOnlyNote}</p>
            {rooms.length === 0 ? (
              <p className="empty-inline">مفيش أوض ظاهرة لسه. اعمل مزامنة بعد أول جلسة من الديسكتوب.</p>
            ) : (
              <div className="rooms-grid">
                {rooms.map((room) => (
                  <article className={`room-card ${room.session ? 'room-card-busy' : ''}`} key={room.id}>
                    <div className="room-head">
                      <strong>{room.name}</strong>
                      <span className={room.session ? 'state-tag state-open' : 'state-tag'}>
                        {room.session ? 'محجوزة' : 'فاضية'}
                      </span>
                    </div>
                    <span className="room-note">
                      {room.session ? `من ${formatClock(room.session.started_at)}` : 'جاهزة للحجز'}
                    </span>
                    {room.session ? (
                      <button className="room-button room-button-reserved" type="button" disabled>محجوزة</button>
                    ) : (
                      <div className="room-actions">
                        <button
                          className="room-button"
                          type="button"
                          disabled={!shiftReady}
                          onClick={() => onBook(room)}
                        >
                          بدء
                        </button>
                      </div>
                    )}
                  </article>
                ))}
              </div>
            )}
          </section>
          {sessions.length === 0 ? (
            <EmptyState title="مفيش جلسات مفتوحة في الصالة" text="افتح جلسة جديدة أو اعمل مزامنة لعرض جلسات الكمبيوتر." />
          ) : (
            <div className="card-list">
              {sessions.map((session) => {
                const charge = currentCharge(session)
                const orders = sessionTabTotal(data.rows, session.id)
                const paid = sessionPayments(data.rows, session.id)
                const remaining = Math.max(0, charge + orders - paid)
                return (
                  <article className="card session-card" key={String(session.id)}>
                    <div className="item-head">
                      <div className="item-avatar"><Gamepad2 size={20} /></div>
                      <div className="item-main">
                        <strong>{hallDeviceLabel(session)}</strong>
                        <span>
                          {session.customer_name ? String(session.customer_name) : 'بدون اسم عميل'}
                          {asNumber(session.player_count, 1) > 1 ? ` · ${formatNumber(asNumber(session.player_count), 0)} لاعبين` : ''}
                        </span>
                      </div>
                      <span className={`state-tag ${session.status === 'paused' ? 'state-paused' : 'state-open'}`}>
                        {session.status === 'paused' ? 'متوقفة مؤقتًا' : 'مفتوحة'}
                      </span>
                    </div>
                    <div className="session-figures">
                      <span className="figure"><span>مدة الجلسة</span><b>{elapsedLabel(elapsedSeconds(session))}</b></span>
                      <span className="figure"><span>حساب الوقت</span><b>{formatMoney(charge)}</b></span>
                      <span className="figure"><span>طلبات</span><b>{formatMoney(orders)}</b></span>
                      <span className="figure"><span>متبقي</span><b className={remaining > 0 ? 'negative' : 'positive'}>{formatMoney(remaining)}</b></span>
                    </div>
                    <div className="session-foot">
                      <span>بدأت {formatTime(String(session.started_at ?? ''))}</span>
                      {paid > 0 && <span>مدفوع {formatMoney(paid)}</span>}
                    </div>
                    <button
                      className="outline-button full-button"
                      disabled={!shiftReady}
                      onClick={() => {
                        if (window.confirm(`إغلاق الجلسة بتكلفة ${formatMoney(charge)}؟`)) onClose(session)
                      }}
                    >
                      إغلاق الجلسة
                    </button>
                  </article>
                )
              })}
            </div>
          )}
          {endedToday.length > 0 && (
            <section className="card report-block">
              <div className="card-heading"><h2>انتهت في الوردية</h2><span>{formatNumber(endedToday.length, 0)}</span></div>
              {endedToday.slice(0, 12).map((session) => {
                const charge = asNumber(session.charge)
                const paid = sessionPayments(data.rows, session.id)
                return (
                  <div className="ledger-row" key={String(session.id)}>
                    <div className="ledger-main">
                      <strong>{hallDeviceLabel(session)}</strong>
                      <span>{formatTime(String(session.started_at ?? ''))} ← {formatTime(String(session.ended_at ?? ''))}</span>
                    </div>
                    <div className="ledger-value">
                      <b>{formatMoney(charge)}</b>
                      <span className={paid >= charge ? 'positive' : 'negative'}>
                        {paid >= charge ? 'مدفوعة' : `متبقي ${formatMoney(charge - paid)}`}
                      </span>
                    </div>
                  </div>
                )
              })}
            </section>
          )}
          <p className="report-note">الأرقام من آخر مزامنة على هذا الجهاز. اضغط «مزامنة الآن» في الرئيسية لتحديثها.</p>
        </>
      ) : (
        <>
          {cafeTables.length === 0 && openCafe.length === 0 ? (
            <EmptyState title="مفيش طاولات كافيه" text="أضف ترابيزة من الديسكتوب واعمل مزامنة." />
          ) : (
            <div className="card-list">
              {cafeTables.map((table) => {
                const tab = openCafe.find((row) => String(row.table_id) === String(table.id))
                const items = tab ? itemsOfTab(data.rows, 'table_tab_items', tab.id) : []
                return (
                  <article className="card order-card" key={`table-${String(table.id)}`}>
                    <div className="card-heading">
                      <div>
                        <h2>{String(table.name ?? 'طاولة')}</h2>
                        <span className="muted">
                          {tab
                            ? `${formatNumber(items.length, 0)} عنصر · فتحت ${formatTime(String(tab.opened_at ?? ''))}`
                            : 'متاحة للفتح'}
                        </span>
                      </div>
                      <span className={tab ? 'state-tag state-open' : 'state-tag'}>{
                        tab ? 'مفتوحة' : 'متاحة'
                      }</span>
                    </div>
                    {tab && (items.length === 0 ? <p className="empty-inline">لا توجد طلبات على الطاولة.</p> : (
                      <div className="order-items">
                        {items.map((item) => (
                          <div className="order-item" key={String(item.id)}>
                            <div>
                              <strong>{String(item.product_name ?? 'منتج')}</strong>
                              <span>{formatMoney(asNumber(item.unit_price))} × {formatNumber(asNumber(item.quantity), 0)}</span>
                            </div>
                            <b>{formatMoney(asNumber(item.line_total))}</b>
                          </div>
                        ))}
                      </div>
                    ))}
                    {tab ? (
                      <>
                        <div className="tab-total">
                          <span>إجمالي حساب الطاولة</span>
                          <strong>{formatMoney(cafeTabTotal(data.rows, tab.id))}</strong>
                        </div>
                        <div className="room-actions">
                          <button className="room-button" type="button" disabled={!shiftReady} onClick={() => onAddTableItem(tab)}>
                            <Plus size={14} /> إضافة صنف
                          </button>
                          <button className="room-button room-button-reserved" type="button" disabled={!shiftReady} onClick={() => onCloseTable(tab)}>
                            <Lock size={14} /> قفل الحساب
                          </button>
                        </div>
                      </>
                    ) : (
                      <button className="room-button" type="button" disabled={!shiftReady} onClick={() => onOpenTable(table)}>
                        <Unlock size={14} /> فتح الطاولة
                      </button>
                    )}
                  </article>
                )
              })}
              {cafeTables.length === 0 && openCafe.map((tab) => {
                const items = itemsOfTab(data.rows, 'table_tab_items', tab.id)
                return (
                  <article className="card order-card" key={String(tab.id)}>
                    <div className="card-heading">
                      <div>
                        <h2>{cafeTableLabel(tab)}</h2>
                        <span className="muted">{formatNumber(items.length, 0)} عنصر · فتحت {formatTime(String(tab.opened_at ?? ''))}</span>
                      </div>
                      <span className="state-tag state-open">مفتوحة</span>
                    </div>
                    <div className="tab-total">
                      <span>إجمالي حساب الطاولة</span>
                      <strong>{formatMoney(cafeTabTotal(data.rows, tab.id))}</strong>
                    </div>
                    <div className="room-actions">
                      <button className="room-button" type="button" disabled={!shiftReady} onClick={() => onAddTableItem(tab)}>
                        <Plus size={14} /> إضافة صنف
                      </button>
                      <button className="room-button room-button-reserved" type="button" disabled={!shiftReady} onClick={() => onCloseTable(tab)}>
                        <Lock size={14} /> قفل الحساب
                      </button>
                    </div>
                  </article>
                )
              })}
            </div>
          )}
          {closedCafe.length > 0 && (
            <section className="card report-block">
              <div className="card-heading"><h2>طاولات مقفولة في الوردية</h2><span>{formatNumber(closedCafe.length, 0)}</span></div>
              {closedCafe.slice(0, 12).map((tab) => {
                const sale = saleOfTab(data.rows, tab)
                return (
                  <div className="ledger-row" key={String(tab.id)}>
                    <div className="ledger-main">
                      <strong>{cafeTableLabel(tab)}</strong>
                      <span>{sale ? String(sale.invoice_no ?? 'فاتورة') : 'بدون فاتورة'} · {formatTime(String(tab.closed_at ?? ''))}</span>
                    </div>
                    <div className="ledger-value">
                      <b>{formatMoney(asNumber(sale?.total ?? cafeTabTotal(data.rows, tab.id)))}</b>
                      <span>مقفولة</span>
                    </div>
                  </div>
                )
              })}
            </section>
          )}
          <p className="report-note">فتح الطاولة وإضافة الأصناف وقفل الحساب بيتحفظوا في الطابور ويوصلوا للديسكتوب.</p>
        </>
      )}
    </>
  )
}

function OrdersScreen({
  data, shiftReady, onAdd, onCancel, onChange,
}: {
  data: ViewData
  shiftReady: boolean
  onAdd: () => void
  onCancel: (id: unknown) => void
  onChange: (item: Record<string, unknown>, delta: number) => void
}) {
  const tabs = activeTabs(data)
  const cafe = cafeTabs(data)
  return (
    <>
      <PageHeading
        title="الطلبات"
        subtitle={`${formatNumber(tabs.length, 0)} طلب صالة · ${formatNumber(cafe.length, 0)} طاولة كافيه`}
        action={<button className="primary-button compact-button" onClick={onAdd} disabled={!shiftReady}><Plus size={16} /> طلب جديد</button>}
      />
      {!shiftReady && <p className="blocked-hint">{SHIFT_REQUIRED} قبل إضافة أو تعديل أي طلب.</p>}
      <div className="section-title-row"><h2>طلبات الصالة</h2><span className="date-chip">قابلة للتعديل</span></div>
      {tabs.length === 0 ? <EmptyState title="مفيش طلبات مفتوحة" text="الطلبات بتظهر بعد وجود جلسة أو تاب مفتوح في المزامنة." /> : (
        <div className="card-list">
          {tabs.map((tab) => {
            const items = tabItems(data, tab.id)
            const total = orderTotal(data, tab.id)
            return (
              <article className="card order-card" key={String(tab.id)}>
                <div className="card-heading">
                  <div>
                    <h2>{hallDeviceLabel(tab)}</h2>
                    <span className="muted">{items.length} عنصر · {formatTime(String(tab.opened_at ?? ''))}</span>
                  </div>
                  <strong className="order-total">{formatMoney(total)}</strong>
                </div>
                {items.length === 0 ? <p className="empty-inline">لا توجد عناصر في الطلب.</p> : (
                  <div className="order-items">
                    {items.map((item) => (
                      <div className="order-item" key={String(item.id)}>
                        <div>
                          <strong>{String(item.product_name ?? 'منتج')}</strong>
                          <span>{formatMoney(asNumber(item.unit_price))} × {formatNumber(asNumber(item.quantity), 0)}</span>
                        </div>
                        <div className="quantity-controls">
                          <button aria-label="تقليل الكمية" disabled={!shiftReady} onClick={() => onChange(item, -1)}><Minus size={15} /></button>
                          <b>{formatNumber(asNumber(item.quantity), 0)}</b>
                          <button aria-label="زيادة الكمية" disabled={!shiftReady} onClick={() => onChange(item, 1)}><Plus size={15} /></button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
                {items.length > 0 && (
                  <button
                    className="text-danger-button"
                    disabled={!shiftReady}
                    onClick={() => {
                      if (window.confirm('إلغاء كل عناصر الطلب؟')) onCancel(tab.id)
                    }}
                  >
                    إلغاء الطلب
                  </button>
                )}
              </article>
            )
          })}
        </div>
      )}

      <div className="section-title-row"><h2>طلبات الكافيه</h2><span className="date-chip">عرض فقط</span></div>
      {cafe.length === 0 ? (
        <EmptyState title="مفيش طاولات كافيه مفتوحة" text="طلبات الكافيه تظهر بعد فتح الطاولة من برنامج الكمبيوتر." />
      ) : (
        <div className="card-list">
          {cafe.map((tab) => {
            const items = itemsOfTab(data.rows, 'table_tab_items', tab.id)
            return (
              <article className="card order-card" key={String(tab.id)}>
                <div className="card-heading">
                  <div>
                    <h2>{cafeTableLabel(tab)}</h2>
                    <span className="muted">{items.length} عنصر · {formatTime(String(tab.opened_at ?? ''))}</span>
                  </div>
                  <strong className="order-total">{formatMoney(cafeTabTotal(data.rows, tab.id))}</strong>
                </div>
                {items.length === 0 ? <p className="empty-inline">لا توجد عناصر على الطاولة.</p> : (
                  <div className="order-items">
                    {items.map((item) => (
                      <div className="order-item" key={String(item.id)}>
                        <div>
                          <strong>{String(item.product_name ?? 'منتج')}</strong>
                          <span>{formatMoney(asNumber(item.unit_price))} × {formatNumber(asNumber(item.quantity), 0)}</span>
                        </div>
                        <b>{formatMoney(asNumber(item.line_total))}</b>
                      </div>
                    ))}
                  </div>
                )}
              </article>
            )
          })}
        </div>
      )}
      <p className="report-note">طلبات الكافيه للعرض فقط على الموبايل؛ الإضافة والتعديل من برنامج الكمبيوتر.</p>
    </>
  )
}

function PaymentsScreen({
  data, shiftReady, onOpen, onAddCustomer, onCredit,
}: {
  data: ViewData
  shiftReady: boolean
  onOpen: (dialog: Dialog) => void
  onAddCustomer: () => void
  onCredit: (customer: CustomerBalance, kind: 'credit_charge' | 'credit_payment') => void
}) {
  const movements = [...rowsOf(data.rows, 'cash_movements')]
    .filter((row) => isToday(row.created_at))
    .sort((left, right) => String(right.created_at).localeCompare(String(left.created_at)))
  const deposits = rowsOf(data.rows, 'session_deposits').filter((row) => isToday(row.created_at))
  const sales = rowsOf(data.rows, 'sales').filter((row) => isToday(row.created_at))
  const withdrawals = rowsOf(data.rows, 'employee_product_withdrawals')
    .filter((row) => isToday(row.created_at))
    .sort((left, right) => String(right.created_at).localeCompare(String(left.created_at)))
  const balances = customerBalances(data.rows)
  const debts = balances.reduce((sum, customer) => sum + Math.max(0, customer.balance), 0)
  const collected = deposits.reduce((sum, row) => sum + asNumber(row.amount), 0)
    + sales.reduce((sum, row) => sum + asNumber(row.paid_amount), 0)
    + movements.filter((row) => row.kind === 'in').reduce((sum, row) => sum + asNumber(row.amount), 0)
  const expenses = movements.filter((row) => row.kind === 'out')
    .reduce((sum, row) => sum + asNumber(row.amount), 0)
  const advances = movements.filter((row) => row.kind === 'withdraw')
    .reduce((sum, row) => sum + asNumber(row.amount), 0)
  const withdrawalTotal = withdrawals.reduce((sum, row) => sum + asNumber(row.total), 0)
  return (
    <>
      <PageHeading
        title="المدفوعات"
        subtitle="تحصيل ومصروفات وسلف وسحوبات وحركة الخزنة"
        action={<button className="primary-button compact-button" onClick={() => onOpen('payment')} disabled={!shiftReady}><Plus size={16} /> تحصيل</button>}
      />
      {!shiftReady && <p className="blocked-hint">{SHIFT_REQUIRED} قبل تسجيل أي حركة مالية.</p>}
      <div className="quick-actions">
        <QuickAction icon={<CreditCard />} label="تحصيل" onClick={() => onOpen('payment')} disabled={!shiftReady} />
        <QuickAction icon={<ArrowDownLeft />} label="مصروف" onClick={() => onOpen('expense')} disabled={!shiftReady} />
        <QuickAction icon={<Wallet />} label="سلفة" onClick={() => onOpen('advance')} disabled={!shiftReady} />
        <QuickAction icon={<Package />} label="سحب صنف" onClick={() => onOpen('withdrawal')} disabled={!shiftReady} />
      </div>
      <section className="card report-block">
        <div className="card-heading"><h2>ملخص اليوم</h2><span className="date-chip">اليوم</span></div>
        <ReportRow label="التحصيل" value={formatMoney(collected)} />
        <ReportRow label="المصروفات" value={formatMoney(expenses)} />
        <ReportRow label="السلف" value={formatMoney(advances)} />
        <ReportRow label="سحوبات الأصناف" value={formatMoney(withdrawalTotal)} />
        <ReportRow label="مديونيات العملاء" value={formatMoney(debts)} strong />
      </section>
      <section className="card report-block">
        <div className="card-heading"><h2>التحصيلات</h2><CreditCard size={18} /></div>
        {deposits.length === 0 && sales.length === 0 ? <p className="muted">لا توجد تحصيلات اليوم.</p> : (
          <>
            {deposits.slice(0, 15).map((row) => (
              <div className="ledger-row" key={`deposit-${String(row.id)}`}>
                <div className="ledger-main">
                  <strong>دفعة جلسة</strong>
                  <span>{String(row.customer_name || 'بدون اسم')} · {formatTime(String(row.created_at ?? ''))}</span>
                </div>
                <div className="ledger-value"><b className="positive">{formatMoney(asNumber(row.amount))}</b></div>
              </div>
            ))}
            {sales.slice(0, 15).map((row) => (
              <div className="ledger-row" key={`sale-${String(row.id)}`}>
                <div className="ledger-main">
                  <strong>فاتورة {String(row.source === 'cafe' ? 'كافيه' : 'صالة')}</strong>
                  <span>{String(row.invoice_no || 'بدون رقم')} · {formatTime(String(row.created_at ?? ''))}</span>
                </div>
                <div className="ledger-value"><b className="positive">{formatMoney(asNumber(row.paid_amount))}</b></div>
              </div>
            ))}
          </>
        )}
      </section>
      <section className="card report-block">
        <div className="card-heading"><h2>حركة الخزنة</h2><ReceiptText size={18} /></div>
        {movements.length === 0 ? <p className="muted">لا توجد حركات اليوم.</p> : movements.slice(0, 30).map((row) => (
          <div className="ledger-row" key={String(row.id)}>
            <div className="ledger-main">
              <strong>{movementLabel(row.kind)}</strong>
              <span>{String(row.reason || 'بدون بيان')}</span>
              <span>{formatTime(String(row.created_at ?? ''))}</span>
            </div>
            <div className="ledger-value">
              <b className={row.kind === 'out' || row.kind === 'withdraw' ? 'negative' : 'positive'}>
                {row.kind === 'out' || row.kind === 'withdraw' ? '−' : '+'}{formatMoney(asNumber(row.amount))}
              </b>
            </div>
          </div>
        ))}
      </section>
      <section className="card report-block">
        <div className="card-heading"><h2>سحوبات الأصناف</h2><span>{formatNumber(withdrawals.length, 0)}</span></div>
        {withdrawals.length === 0 ? <p className="muted">لا توجد سحوبات اليوم.</p> : withdrawals.slice(0, 20).map((row) => (
          <div className="ledger-row" key={String(row.id)}>
            <div className="ledger-main">
              <strong>{String(row.product_name ?? 'صنف')} × {formatNumber(asNumber(row.quantity), 0)}</strong>
              <span>{String(row.reason || 'بدون بيان')}</span>
            </div>
            <div className="ledger-value"><b className="negative">{formatMoney(asNumber(row.total))}</b></div>
          </div>
        ))}
      </section>
      <section className="card report-block">
        <div className="card-heading">
          <div className="settings-title"><Users size={18} /><h2>العملاء والآجل</h2></div>
          <button className="outline-button compact-button" type="button" onClick={onAddCustomer}>
            <UserPlus size={15} /> عميل جديد
          </button>
        </div>
        {balances.length === 0 ? <p className="muted">لا يوجد عملاء حتى الآن.</p> : balances.map((customer) => (
          <div className="ledger-row" key={customer.id || customer.name}>
            <div className="ledger-main">
              <strong>{customer.name}</strong>
              <span>آجل {formatMoney(customer.charged)} · مدفوع {formatMoney(customer.paid)}</span>
            </div>
            <div className="ledger-value">
              <b className={customer.balance > 0 ? 'negative' : 'positive'}>{formatMoney(customer.balance)}</b>
              <div className="room-actions">
                <button className="room-button" type="button" disabled={!shiftReady} onClick={() => onCredit(customer, 'credit_charge')}>آجل</button>
                <button className="room-button room-button-reserved" type="button" disabled={!shiftReady} onClick={() => onCredit(customer, 'credit_payment')}>سداد</button>
              </div>
            </div>
          </div>
        ))}
      </section>
    </>
  )
}

function InventoryScreen({ data }: { data: ViewData }) {
  const products = [...entityRows(data, 'products')].sort(
    (left, right) => String(left.name ?? '').localeCompare(String(right.name ?? ''), 'ar'),
  )
  const tracked = products.filter(tracksStock)
  const units = tracked.reduce((sum, row) => sum + asNumber(row.quantity), 0)
  const stockValue = tracked.reduce(
    (sum, row) => sum + asNumber(row.quantity) * asNumber(row.purchase_price),
    0,
  )
  const lowStock = tracked.filter((row) => asNumber(row.quantity) <= 3)
  return (
    <>
      <PageHeading title="المخزون" subtitle={`${formatNumber(products.length, 0)} منتج من المزامنة`} />
      <div className="metrics-grid">
        <MetricCard icon={<Boxes />} label="عدد المنتجات" value={formatNumber(products.length, 0)} accent="blue" />
        <MetricCard icon={<Package />} label="وحدات متتبعة" value={formatNumber(units, 0)} accent="cyan" />
        <MetricCard icon={<CircleDollarSign />} label="قيمة المخزون" value={formatMoney(stockValue)} accent="green" />
        <MetricCard icon={<Bell />} label="قارب على النفاد" value={formatNumber(lowStock.length, 0)} accent="orange" />
      </div>
      {products.length === 0 ? (
        <EmptyState title="مفيش منتجات" text="المنتجات تظهر هنا بعد المزامنة مع الديسكتوب. لا تُنشأ منتجات من الموبايل." />
      ) : (
        <div className="card-list">
          {products.map((product) => {
            const quantity = asNumber(product.quantity)
            const trackedRow = tracksStock(product)
            const inactive = product.is_active !== undefined && !Boolean(product.is_active)
            return (
              <article className="card inventory-card" key={String(product.id)}>
                <div className="item-head">
                  <div className="item-avatar"><Boxes size={20} /></div>
                  <div className="item-main">
                    <strong>{String(product.name ?? 'منتج')}</strong>
                    <span>{String(product.category ?? 'أخرى')}{inactive ? ' · غير نشط' : ''}</span>
                  </div>
                  <span className={`state-tag ${trackedRow && quantity <= 3 ? 'state-low' : 'state-open'}`}>
                    {trackedRow ? `${formatNumber(quantity, 0)} متاح` : 'بدون تتبع'}
                  </span>
                </div>
                <div className="inventory-prices">
                  <span>بيع: <b>{formatMoney(asNumber(product.selling_price))}</b></span>
                  <span>شراء: <b>{formatMoney(asNumber(product.purchase_price))}</b></span>
                  {trackedRow && <span>قيمة: <b>{formatMoney(quantity * asNumber(product.purchase_price))}</b></span>}
                </div>
              </article>
            )
          })}
        </div>
      )}
    </>
  )
}

function ReportsScreen({
  data, day, week, shiftReady, onOpen,
}: {
  data: ViewData
  day: Summary
  week: Summary
  shiftReady: boolean
  onOpen: (dialog: Dialog) => void
}) {
  const [section, setSection] = useState<'reports' | 'accounts'>('reports')
  const orderedProducts = topProducts(data.rows)
  const shifts = shiftLedger(data.rows)
  const todayMovements = rowsOf(data.rows, 'cash_movements')
    .filter((row) => isToday(row.created_at))
    .sort((left, right) => String(right.created_at).localeCompare(String(left.created_at)))
  const todayWithdrawals = rowsOf(data.rows, 'employee_product_withdrawals')
    .filter((row) => isToday(row.created_at))
    .sort((left, right) => String(right.created_at).localeCompare(String(left.created_at)))
  const todayAdvances = todayMovements.filter((row) => row.kind === 'withdraw')
  return (
    <>
      <PageHeading title="التقارير والحسابات" subtitle="ملخص الصالة والكافيه من آخر مزامنة" />
      <Segmented
        value={section}
        onChange={setSection}
        options={[
          { id: 'reports', label: 'التقارير' },
          { id: 'accounts', label: 'الحسابات' },
        ]}
      />
      {section === 'reports' ? (
        <>
          <section className="card report-block">
            <div className="card-heading"><h2>النهارده</h2><span className="date-chip">اليوم</span></div>
            <div className="area-totals">
              <span><Gamepad2 size={15} /> الصالة <b>{formatMoney(day.hallValue)}</b></span>
              <span><Table2 size={15} /> الكافيه <b>{formatMoney(day.cafeValue)}</b></span>
            </div>
            <ReportRow label="إجمالي البيع" value={formatMoney(day.hallValue + day.cafeValue + day.hallSalesValue)} />
            <ReportRow label="المحصّل فعليًا" value={formatMoney(day.collected)} />
            <ReportRow label="المصروفات" value={formatMoney(day.expenses)} />
            <ReportRow label="الصافي" value={formatMoney(day.net)} strong />
            <ReportRow label="جلسات منتهية / مفتوحة" value={`${formatNumber(day.sessionsEnded, 0)} / ${formatNumber(day.sessionsOpen, 0)}`} />
            <ReportRow label="طاولات مقفولة / مفتوحة" value={`${formatNumber(day.cafeClosed, 0)} / ${formatNumber(day.cafeOpen, 0)}`} />
          </section>
          <section className="card report-block">
            <div className="card-heading"><h2>آخر 7 أيام</h2><span className="date-chip">7 أيام</span></div>
            <div className="area-totals">
              <span><Gamepad2 size={15} /> الصالة <b>{formatMoney(week.hallValue)}</b></span>
              <span><Table2 size={15} /> الكافيه <b>{formatMoney(week.cafeValue)}</b></span>
            </div>
            <ReportRow label="إجمالي البيع" value={formatMoney(week.hallValue + week.cafeValue + week.hallSalesValue)} />
            <ReportRow label="المحصّل فعليًا" value={formatMoney(week.collected)} />
            <ReportRow label="المصروفات" value={formatMoney(week.expenses)} />
            <ReportRow label="الصافي" value={formatMoney(week.net)} strong />
            <ReportRow label="جلسات منتهية" value={formatNumber(week.sessionsEnded, 0)} />
            <ReportRow label="فواتير الكافيه" value={formatNumber(week.salesCount, 0)} />
          </section>
          <section className="card report-block">
            <div className="card-heading"><h2>مديونيات العملاء</h2><CreditCard size={18} /></div>
            {customerBalances(data.rows).filter((customer) => customer.balance !== 0).length === 0
              ? <p className="muted">لا توجد مديونيات.</p>
              : customerBalances(data.rows)
                .filter((customer) => customer.balance !== 0)
                .map((customer) => (
                  <ReportRow
                    key={customer.id || customer.name}
                    label={customer.name}
                    value={formatMoney(customer.balance)}
                  />
                ))}
          </section>
          <section className="card report-block">
            <div className="card-heading"><h2>أكثر المنتجات</h2><Package size={18} /></div>
            {orderedProducts.length
              ? orderedProducts.map(([name, count]) => <ReportRow key={name} label={name} value={formatNumber(count, 0)} />)
              : <p className="muted">لا توجد عناصر منتجات محفوظة حتى الآن.</p>}
          </section>
          <p className="report-note">قيمة الصالة = مجموع تكلفة الجلسات المنتهية، والكافيه = إجمالي فواتير الطاولات. التقرير يعرض ما وصل إلى الهاتف فقط.</p>
        </>
      ) : (
        <>
          <section className="card report-block">
            <div className="card-heading"><div className="settings-title"><Calculator size={18} /><h2>خزنة اليوم</h2></div><span className="date-chip">اليوم</span></div>
            <ReportRow label="محصّل جلسات الصالة" value={formatMoney(day.hallCollected)} />
            <ReportRow label="فواتير الكافيه المدفوعة" value={formatMoney(day.cafeCollected)} />
            <ReportRow label="إجمالي المحصّل" value={formatMoney(day.collected)} strong />
            <ReportRow label="المصروفات" value={formatMoney(day.expenses)} />
            <ReportRow label="صافي الخزنة" value={formatMoney(day.net)} strong />
          </section>
          <section className="card report-block">
            <div className="card-heading"><h2>الورديات وتقفيل الأيام</h2><Users size={18} /></div>
            {shifts.length === 0 ? <p className="muted">لا توجد ورديات في المزامنة بعد.</p> : shifts.slice(0, 20).map((entry) => (
              <div className="shift-card" key={entry.id}>
                <div className="shift-head">
                  <div>
                    <strong>وردية {entry.owner}</strong>
                    <span className="muted">{formatDay(entry.opened_at)}</span>
                  </div>
                  <span className={`state-tag ${entry.status === 'open' ? 'state-open' : 'state-paused'}`}>
                    {entry.status === 'open' ? 'مفتوحة' : 'مقفولة'}
                  </span>
                </div>
                <div className="shift-figures">
                  <span><span>فتح</span><b>{formatClock(entry.opened_at)}</b></span>
                  <span><span>قفل</span><b>{entry.closed_at ? formatClock(entry.closed_at) : '—'}</b></span>
                  <span><span>المحصّل</span><b className="positive">{formatMoney(entry.collected)}</b></span>
                  <span><span>المصروف</span><b className="negative">{formatMoney(entry.expenses)}</b></span>
                </div>
                {entry.openSessions > 0 && (
                  <span className="state-tag state-open">{formatNumber(entry.openSessions, 0)} جلسة مفتوحة</span>
                )}
              </div>
            ))}
            <p className="report-note">كل وردية بتاريخها ووقت فتحها وقفلها والمحصّل فيها. الفتح والقفل يتمان من برنامج الكمبيوتر.</p>
          </section>
          <section className="card report-block">
            <div className="card-heading"><h2>تسجيل حركة مالية</h2><Coins size={18} /></div>
            <div className="quick-actions">
              <QuickAction icon={<ArrowDownLeft />} label="سلفة" onClick={() => onOpen('advance')} disabled={!shiftReady} />
              <QuickAction icon={<Package />} label="سحب صنف" onClick={() => onOpen('withdrawal')} disabled={!shiftReady} />
              <QuickAction icon={<Plus />} label="إضافة رصيد" onClick={() => onOpen('balance_add')} disabled={!shiftReady} />
              <QuickAction icon={<Minus />} label="سحب رصيد" onClick={() => onOpen('balance_withdraw')} disabled={!shiftReady} />
            </div>
            {!shiftReady && <p className="blocked-hint">{SHIFT_REQUIRED} من الكمبيوتر قبل تسجيل الحركات.</p>}
          </section>
          <section className="card report-block">
            <div className="card-heading"><h2>سلف وسحوبات اليوم</h2><Wallet size={18} /></div>
            {todayAdvances.length === 0 && todayWithdrawals.length === 0 ? (
              <p className="muted">لا توجد سلف أو سحوبات اليوم.</p>
            ) : (
              <>
                {todayAdvances.map((row) => (
                  <div className="ledger-row" key={`advance-${String(row.id)}`}>
                    <div className="ledger-main">
                      <strong>سلفة</strong>
                      <span>{String(row.reason || 'بدون بيان')}</span>
                      <span>{formatTime(String(row.created_at ?? ''))}</span>
                    </div>
                    <div className="ledger-value"><b className="negative">−{formatMoney(asNumber(row.amount))}</b></div>
                  </div>
                ))}
                {todayWithdrawals.map((row) => (
                  <div className="ledger-row" key={`withdrawal-${String(row.id)}`}>
                    <div className="ledger-main">
                      <strong>سحب صنف</strong>
                      <span>{String(row.product_name ?? 'صنف')} × {formatNumber(asNumber(row.quantity), 0)}{row.reason ? ` · ${String(row.reason)}` : ''}</span>
                      <span>{formatTime(String(row.created_at ?? ''))}</span>
                    </div>
                    <div className="ledger-value"><b className="negative">{formatMoney(asNumber(row.total))}</b></div>
                  </div>
                ))}
              </>
            )}
          </section>
          <section className="card report-block">
            <div className="card-heading"><h2>حركة الخزنة اليوم</h2><ReceiptText size={18} /></div>
            {todayMovements.length === 0 ? <p className="muted">لا توجد حركات اليوم.</p> : todayMovements.slice(0, 20).map((row) => {
              const outflow = row.kind === 'out'
              return (
                <div className="ledger-row" key={String(row.id)}>
                  <div className="ledger-main">
                    <strong>{movementLabel(row.kind)}</strong>
                    <span>{String(row.reason || 'بدون بيان')}{row.shift_id ? ` · وردية ${row.shift_id}` : ''}</span>
                    <span>{formatTime(String(row.created_at ?? ''))}</span>
                  </div>
                  <div className="ledger-value">
                    <b className={outflow ? 'negative' : 'positive'}>
                      {outflow ? '−' : '+'}{formatMoney(asNumber(row.amount))}
                    </b>
                  </div>
                </div>
              )
            })}
          </section>
          <p className="report-note">الأرقام بتُحسب من حركات الخزنة والفواتير المتزامنة حتى آخر pull على هذا الجهاز.</p>
        </>
      )}
    </>
  )
}

function ReportRow({ label, value, strong = false }: { label: string; value: string; strong?: boolean }) {
  return <div className={`report-row ${strong ? 'report-row-strong' : ''}`}><span>{label}</span><b>{value}</b></div>
}

function SettingsScreen({
  identity, openShift, summary, pendingCount, busy, connectionText, fontScale, darkMode,
  minimumHour, onMinimumHour, sessionAlerts, onSessionAlerts, stockAlerts, onStockAlerts,
  dailySummary, onDailySummary, branchLocation, syncedSettings, userName, onSync, onTest,
  onFontScale, onDarkMode, onSaveBranchLocation, onSaveUserName, onOpenQueue, onSignOut,
}: {
  identity: Identity
  openShift: Record<string, unknown> | null
  summary: SyncSummary | null
  pendingCount: number
  busy: boolean
  connectionText: string
  fontScale: number
  darkMode: boolean
  minimumHour: boolean
  onMinimumHour: (value: boolean) => void
  sessionAlerts: boolean
  onSessionAlerts: (value: boolean) => void
  stockAlerts: boolean
  onStockAlerts: (value: boolean) => void
  dailySummary: boolean
  onDailySummary: (value: boolean) => void
  branchLocation: string
  syncedSettings: Record<string, unknown>
  userName: string
  onSync: () => void
  onTest: () => void
  onFontScale: (value: number) => void
  onDarkMode: (value: boolean) => void
  onSaveBranchLocation: (value: string) => void
  onSaveUserName: (value: string) => void
  onOpenQueue: () => void
  onSignOut: () => void
}) {
  const [locationDraft, setLocationDraft] = useState(branchLocation)
  const [nameDraft, setNameDraft] = useState(userName || identity.username || '')
  const rates = (syncedSettings.booking_rates ?? {}) as Record<string, unknown>
  const receipt = (syncedSettings.receipt ?? {}) as Record<string, unknown>
  const users = Array.isArray(syncedSettings.users) ? syncedSettings.users as Record<string, unknown>[] : []
  const logoData = typeof syncedSettings.logo_data === 'string' ? syncedSettings.logo_data : ''
  const isOwner = identity.role === 'owner'
  const [codes, setCodes] = useState<ActivationCodeRow[]>([])
  const [codeLabel, setCodeLabel] = useState('')
  const [codeRole, setCodeRole] = useState('staff')
  const [codeDuration, setCodeDuration] = useState<'month' | '3months' | 'year' | 'lifetime'>('month')
  const [codeMax, setCodeMax] = useState(1)
  const [newCode, setNewCode] = useState('')
  const [codeError, setCodeError] = useState('')
  const [codeBusy, setCodeBusy] = useState(false)
  useEffect(() => {
    if (!isOwner) return
    let active = true
    listActivationCodes().then((rows) => { if (active) setCodes(rows) }).catch((e) => { if (active) setCodeError(String(e?.message ?? e)) })
    return () => { active = false }
  }, [isOwner])
  return (
    <>
      <PageHeading title="الإعدادات" subtitle="الحساب والوردية والمزامنة والعرض" />
      <section className="card settings-section">
        <div className="settings-title"><Users size={19} /><h2>الوردية</h2></div>
        {openShift ? (
          <>
            <SettingsRow label="صاحب الوردية" value={shiftOwner(openShift)} />
            <SettingsRow label="وقت الفتح" value={`${formatDay(openShift.opened_at)} · ${formatClock(openShift.opened_at)}`} />
            <SettingsRow label="الحالة" value="مفتوحة" />
          </>
        ) : (
          <p className="blocked-hint">{SHIFT_REQUIRED} من برنامج الكمبيوتر. مفيش عمليات مسموحة على الموبايل قبل كده.</p>
        )}
      </section>
      <section className="card settings-section">
        <div className="settings-title"><ShieldCheck size={19} /><h2>الحساب</h2></div>
        <SettingsRow label="الفرع" value={branchLabel(identity, branchLocation)} />
        <SettingsRow label="الدور" value={normalizeRole(identity.role)} />
        <SettingsRow label="رقم الجهاز" value={identity.device_id} dir="ltr" />
        <div className="stack-form">
          <label htmlFor="display-name">اسم المستخدم في الهيدر</label>
          <input
            id="display-name"
            value={nameDraft}
            maxLength={40}
            placeholder="اسمك اللي يظهر في الترحيب"
            onChange={(event) => setNameDraft(event.target.value)}
          />
          <button
            type="button"
            className="outline-button full-button"
            onClick={() => onSaveUserName(nameDraft)}
            disabled={busy || !nameDraft.trim() || nameDraft.trim() === (userName || identity.username || '').trim()}
          >
            حفظ اسم المستخدم
          </button>
          <p className="form-note">الاسم محفوظ مع جلسة التفعيل على الجهاز، وبيظهر في الهيدر بعد أي ريفريش.</p>
        </div>
        <div className="stack-form">
          <label htmlFor="branch-location">موقع الفرع</label>
          <input
            id="branch-location"
            value={locationDraft}
            maxLength={60}
            placeholder="مثال: سوهاج - فرع الجمهورية"
            onChange={(event) => setLocationDraft(event.target.value)}
          />
          <button
            type="button"
            className="outline-button full-button"
            onClick={() => onSaveBranchLocation(locationDraft)}
            disabled={busy}
          >
            حفظ الموقع
          </button>
          <p className="form-note">الموقع اللي بتحدده من برنامج الكمبيوتر بيظهر هنا تلقائيًا بعد المزامنة. التعديل من هنا محلي على التليفون لحد ما الكمبيوتر يبعت موقع جديد.</p>
        </div>
      </section>
      {isOwner && (
        <section className="card settings-section">
          <div className="settings-title"><ShieldCheck size={19} /><h2>الأكواد</h2></div>
          <p className="form-note">إنشاء وإلغاء أكواد التفعيل. يظهر هذا القسم للمالك فقط.</p>
          {codeError && <p className="blocked-hint">{codeError}</p>}
          {newCode && (
            <div className="stack-form">
              <label>الكود (انسخه الآن، لن يظهر مرة أخرى)</label>
              <input value={newCode} readOnly />
              <button className="primary-button full-button" onClick={() => { navigator.clipboard?.writeText(newCode) }}>نسخ</button>
            </div>
          )}
          <div className="stack-form">
            <label>العنوان</label>
            <input value={codeLabel} onChange={(e) => setCodeLabel(e.target.value)} />
            <label>الدور</label>
            <select value={codeRole} onChange={(e) => setCodeRole(e.target.value)}>
              <option value="owner">owner</option>
              <option value="staff">staff</option>
              <option value="customer">customer</option>
            </select>
            <label>المدة</label>
            <select value={codeDuration} onChange={(e) => setCodeDuration(e.target.value as any)}>
              <option value="month">شهر</option>
              <option value="3months">3 شهور</option>
              <option value="year">سنة</option>
              <option value="lifetime">بدون</option>
            </select>
            <label>عدد الأجهزة</label>
            <input type="number" min={1} value={codeMax} onChange={(e) => setCodeMax(Number(e.target.value) || 1)} />
            <button className="primary-button full-button" disabled={codeBusy || !codeLabel.trim()} onClick={async () => {
              setCodeBusy(true); setCodeError(''); setNewCode('')
              try {
                const c = await createActivationCode(codeLabel.trim(), codeRole, codeDuration, codeMax)
                setNewCode(c)
                setCodes(await listActivationCodes())
              } catch (e: any) {
                const msg = String(e?.message ?? e)
                setCodeError(/too many/i.test(msg) ? 'حاولت كتير استنى شوية' : msg)
              } finally { setCodeBusy(false) }
            }}>إنشاء كود</button>
          </div>
          <div className="stack-form">
            <h3>الأكواد الموجودة</h3>
            {codes.length === 0 && <p className="muted">لا توجد أكواد.</p>}
            {codes.map((c) => (
              <div key={c.id} className="settings-row">
                <span>{c.label} · {c.role} · {c.devices_used}/{c.max_devices} · {c.status}</span>
                {c.status === 'active' && (
                  <button className="outline-button" onClick={async () => {
                    try { await revokeActivationCode(c.id); setCodes(await listActivationCodes()) }
                    catch (e: any) { setCodeError(String(e?.message ?? e)) }
                  }}>إلغاء</button>
                )}
              </div>
            ))}
          </div>
        </section>
      )}
      <section className="card settings-section">
        <div className="settings-title"><LogOut size={19} /><h2>تسجيل الخروج</h2></div>
        <p className="form-note">لو معاك أكتر من كود تفعيل، سجّل الخروج وهترجع لشاشة الكود عشان تدخل بكود تاني. الخروج بيمسح الجلسة والتفعيل المحلي وبيانات الفرع من الموبايل.</p>
        <button className="danger-button full-button" onClick={onSignOut} disabled={busy}>
          <LogOut size={17} /> تسجيل الخروج
        </button>
      </section>
      <section className="card settings-section">
        <div className="settings-title"><RefreshCw size={19} /><h2>المزامنة</h2></div>
        <SettingsRow label="الحالة" value={connectionText} />
        <SettingsRow label="آخر مزامنة" value={formatTime(summary?.last_sync_at)} />
        <SettingsRow label="آخر push" value={formatTime(summary?.last_push_at)} />
        <SettingsRow label="آخر pull" value={`${formatTime(summary?.last_pull_at)} · ${formatNumber(summary?.pulled ?? 0, 0)} عملية`} />
        <SettingsRow label="المنتظر" value={formatNumber(pendingCount, 0)} />
        {summary?.warning && <p className="blocked-hint">{summary.warning}</p>}
        {(summary?.conflicts ?? 0) > 0 && (
          <p className="blocked-hint">
            تعارضات مسجلة: {formatNumber(summary?.conflicts ?? 0, 0)} — آخرها: {summary?.last_conflict}
          </p>
        )}
        <p className="form-note">أول ما تفتح الصفحة أو ترجع للتطبيق، بيتسحب كل الجديد من السحابة تلقائيًا — مش محتاج تمسح بيانات الموقع.</p>
        <div className="button-pair">
          <button className="primary-button full-button" onClick={onSync} disabled={busy}>
            <RefreshCw size={17} className={busy ? 'spin' : ''} /> مزامنة الآن
          </button>
          <button className="outline-button full-button" onClick={onTest} disabled={busy}>
            <Wifi size={17} /> اختبار الاتصال
          </button>
        </div>
        <button className="outline-button full-button" onClick={onOpenQueue}>
          طابور العمليات ({formatNumber(pendingCount, 0)})
        </button>
        {pendingCount > 0 && <p className="blocked-hint">الدفع والمصروفات لا تُرسل قبل توفر shift_id وuser_id صحيحين من الديسكتوب؛ افتح الطابور لعرض السبب وإعادة المحاولة.</p>}
      </section>
      <section className="card settings-section">
        <div className="settings-title"><ReceiptText size={19} /><h2>إعدادات الكمبيوتر</h2></div>
        {Object.keys(syncedSettings).length === 0 ? (
          <p className="muted">لم تصل إعدادات الكمبيوتر بعد. اعمل مزامنة.</p>
        ) : (
          <>
            <SettingsRow label="سعر المالتي" value={formatMoney(asNumber(rates.multi))} />
            <SettingsRow label="سعر المباراة" value={formatMoney(asNumber(rates.per_visit))} />
            <SettingsRow label="سعر الفردي" value={formatMoney(asNumber(rates.individual))} />
            <SettingsRow label="اسم المكان على الفاتورة" value={String(receipt.business_name ?? '—')} />
            <SettingsRow label="هاتف الفاتورة" value={String(receipt.phone ?? '—')} />
            <SettingsRow label="مقاس الورق" value={String(receipt.paper_size ?? '—')} />
            <SettingsRow label="نص أسفل الفاتورة" value={String(receipt.message ?? '—')} />
            {logoData ? <img src={logoData} alt="شعار الفاتورة" className="synced-logo" /> : null}
            <div className="settings-title"><Users size={17} /><h2>المستخدمون والصلاحيات</h2></div>
            {users.length === 0 ? <p className="muted">لا يوجد مستخدمون في الإعدادات المرسلة.</p> : users.filter((user) => !user.is_deleted).map((user) => (
              <div className="ledger-row" key={String(user.id ?? user.username)}>
                <div className="ledger-main">
                  <strong>{String(user.display_name ?? user.username ?? 'مستخدم')}</strong>
                  <span>{normalizeRole(String(user.role ?? ''))} · {user.is_active === false ? 'موقوف' : 'نشط'}</span>
                </div>
                <div className="ledger-value">
                  <span>{Array.isArray(user.permissions) && user.permissions.length ? `${user.permissions.length} صلاحية` : 'كل الصلاحيات'}</span>
                </div>
              </div>
            ))}
          </>
        )}
      </section>
      <section className="card settings-section">
        <div className="settings-title"><Timer size={19} /><h2>إعدادات التشغيل</h2></div>
        <SettingsRow label="أقل مدة محسوبة: ساعة كاملة" control={
          <button className={`toggle ${minimumHour ? 'toggle-on' : ''}`} role="switch" aria-checked={minimumHour} onClick={() => onMinimumHour(!minimumHour)}><span /></button>
        } />
        <p className="setting-help">لو الجلسة أقل من ساعة، بتتحسب ساعة كاملة. الأكثر من ساعة بيتحسب بالدقيقة من غير تقريب.</p>
        <SettingsRow label="تنبيه الجلسات المفتوحة" control={
          <button className={`toggle ${sessionAlerts ? 'toggle-on' : ''}`} role="switch" aria-checked={sessionAlerts} onClick={() => onSessionAlerts(!sessionAlerts)}><span /></button>
        } />
        <p className="setting-help">بينبهك لو أوضة قعدت مفتوحة أكتر من ساعتين. مفيش إغلاق تلقائي.</p>
        <SettingsRow label="تنبيه المخزون" control={
          <button className={`toggle ${stockAlerts ? 'toggle-on' : ''}`} role="switch" aria-checked={stockAlerts} onClick={() => onStockAlerts(!stockAlerts)}><span /></button>
        } />
        <p className="setting-help">بينبهك لما صنف يقرّب يخلص. حد أدنى افتراضي 5.</p>
        <SettingsRow label="ملخص يومي" control={
          <button className={`toggle ${dailySummary ? 'toggle-on' : ''}`} role="switch" aria-checked={dailySummary} onClick={() => onDailySummary(!dailySummary)}><span /></button>
        } />
        <p className="setting-help">أول ما تفتح التطبيق، بتلاقي ملخص مبيعات أمس والمصروفات والسلف وعدد الجلسات، مرة في اليوم.</p>
        <SettingsRow label="تراجع عن آخر حركة" value="متاح 5 دقايق" />
        <p className="setting-help">يرجّع آخر سحب أو إضافة أو سلفة لو غلطت فيها، كحركة عكسية مسجلة مش حذف.</p>
      </section>
      <section className="card settings-section">
        <div className="settings-title"><Smartphone size={19} /><h2>العرض</h2></div>
        <SettingsRow
          label="الوضع الليلي"
          control={<button className={`toggle ${darkMode ? 'toggle-on' : ''}`} role="switch" aria-checked={darkMode} onClick={() => onDarkMode(!darkMode)}><span /></button>}
        />
        <SettingsRow
          label="حجم الخط"
          control={<div className="font-control"><button aria-label="تصغير الخط" onClick={() => onFontScale(Math.max(0.9, fontScale - 0.1))}>A−</button><span>{formatNumber(fontScale, 1)}×</span><button aria-label="تكبير الخط" onClick={() => onFontScale(Math.min(1.2, fontScale + 0.1))}>A+</button></div>}
        />
      </section>
      <section className="card settings-section">
        <div className="settings-title"><Bell size={19} /><h2>عن التطبيق</h2></div>
        <SettingsRow label="الإصدار" value={APP_VERSION} />
        <SettingsRow label="المطوّر" value="Hossam Eldenary" />
      </section>
    </>
  )
}

function SettingsRow({
  label, value, control, dir,
}: { label: string; value?: string; control?: ReactNode; dir?: 'ltr' | 'rtl' }) {
  return (
    <div className="settings-row">
      <span>{label}</span>
      {control ?? <b dir={dir}>{value}</b>}
    </div>
  )
}

function SessionForm({
  data, shiftReady, onSubmit,
}: { data: ViewData; shiftReady: boolean; onSubmit: (event: FormEvent<HTMLFormElement>) => void }) {
  const knownDevices = deviceChoices(data)
  return (
    <form className="stack-form" onSubmit={onSubmit}>
      {!shiftReady && <p className="blocked-hint">{SHIFT_REQUIRED} قبل فتح جلسة.</p>}
      {knownDevices.length > 0 && (
        <label className="field-label">أجهزة ظهرت في المزامنة</label>
      )}
      <label htmlFor="device-id">رقم الجهاز</label>
      <input id="device-id" name="device_id" inputMode="numeric" placeholder="مثال: 4" required />
      <label htmlFor="device-name">اسم الجهاز</label>
      <input id="device-name" name="device_name" list="known-devices" placeholder="اكتب الاسم أو اختره" required />
      <datalist id="known-devices">
        {knownDevices.map((device) => <option key={device.id} value={device.name}>{device.id}</option>)}
      </datalist>
      <label htmlFor="hourly-rate">سعر الساعة</label>
      <input id="hourly-rate" name="hourly_rate" type="number" min="0.01" step="0.01" required />
      <label htmlFor="customer-name">اسم العميل <span className="muted">(اختياري)</span></label>
      <input id="customer-name" name="customer_name" />
      <p className="form-note">لا تُنشأ قائمة أجهزة جديدة على السحابة؛ أدخل رقم الجهاز كما هو في الديسكتوب.</p>
      <button className="primary-button full-button" type="submit" disabled={!shiftReady}><Check size={18} /> فتح الجلسة</button>
    </form>
  )
}

function BookingForm({
  room, busy, errorText, onSubmit,
}: {
  room: Room
  busy: boolean
  errorText: string
  onSubmit: (values: { customerName: string; from: string }) => void
}) {
  const [customerName, setCustomerName] = useState('')
  const [from, setFrom] = useState(() => new Date().toTimeString().slice(0, 5))
  return (
    <form
      className="stack-form"
      onSubmit={(event) => {
        event.preventDefault()
        onSubmit({ customerName: customerName.trim(), from })
      }}
    >
      <p className="form-note">الأوضة: {room.name}</p>
      <label htmlFor="booking-customer">اسم العميل <span className="muted">(اختياري)</span></label>
      <input
        id="booking-customer"
        value={customerName}
        onChange={(event) => setCustomerName(event.target.value)}
        placeholder="بدون اسم"
      />
      <label htmlFor="booking-from">محجوزة من الساعة</label>
      <input
        id="booking-from"
        type="time"
        value={from}
        onChange={(event) => setFrom(event.target.value)}
        required
      />
      {errorText && <p className="inline-error" role="alert">{errorText}</p>}
      <button className="primary-button full-button" type="submit" disabled={busy}>
        <Check size={18} /> احجز
      </button>
    </form>
  )
}

function OrderForm({
  data, shiftReady, onSubmit,
}: { data: ViewData; shiftReady: boolean; onSubmit: (event: FormEvent<HTMLFormElement>) => void }) {
  const tabs = activeTabs(data)
  const products = productChoices(data)
  const [selectedProduct, setSelectedProduct] = useState('')
  const product = products.find((item) => String(item.id) === selectedProduct)
  return (
    <form className="stack-form" onSubmit={onSubmit}>
      {!shiftReady && <p className="blocked-hint">{SHIFT_REQUIRED} قبل إضافة طلب.</p>}
      <label htmlFor="order-tab">الجلسة / التاب</label>
      <select id="order-tab" name="tab_id" required defaultValue="">
        <option value="" disabled>اختر جلسة مفتوحة</option>
        {tabs.map((tab) => <option key={String(tab.id)} value={String(tab.id)}>{hallDeviceLabel(tab)}</option>)}
      </select>
      <label htmlFor="order-product">المنتج</label>
      <select
        id="order-product"
        name="product_id"
        value={selectedProduct}
        onChange={(event) => setSelectedProduct(event.target.value)}
      >
        <option value="">منتج يدوي / غير معروف</option>
        {products.map((item) => (
          <option key={String(item.id)} value={String(item.id)}>
            {String(item.name)} — مخزون {formatNumber(asNumber(item.quantity), 0)}
          </option>
        ))}
      </select>
      {!product && <>
        <label htmlFor="product-name">اسم المنتج</label>
        <input id="product-name" name="product_name" required />
        <label htmlFor="unit-price">سعر الوحدة</label>
        <input id="unit-price" name="unit_price" type="number" min="0" step="0.01" required />
      </>}
      <label htmlFor="product-quantity">الكمية</label>
      <input id="product-quantity" name="quantity" type="number" min="1" step="1" defaultValue="1" required />
      {tabs.length === 0 && <p className="inline-error">لا يوجد تاب مفتوح. افتح جلسة أولًا أو زامن جلسة الكمبيوتر.</p>}
      <p className="form-note">الإجمالي يُحسب من سعر الوحدة × الكمية، ويتحدث عند تعديل الكمية.</p>
      <button className="primary-button full-button" type="submit" disabled={!shiftReady || tabs.length === 0}><Plus size={18} /> إضافة الطلب</button>
    </form>
  )
}

function TableOrderForm({
  data, tab, onSubmit,
}: {
  data: ViewData
  tab: Record<string, unknown>
  onSubmit: (event: FormEvent<HTMLFormElement>) => void
}) {
  const products = productChoices(data)
  return (
    <form className="stack-form" onSubmit={onSubmit}>
      <p className="form-note">الطاولة: {cafeTableLabel(tab)}</p>
      <label htmlFor="table-product">الصنف</label>
      <select id="table-product" name="product_id" required defaultValue="">
        <option value="" disabled>اختر الصنف</option>
        {products.map((row) => (
          <option key={String(row.id)} value={String(row.id)}>
            {String(row.name ?? 'منتج')} — متاح {formatNumber(asNumber(row.quantity), 0)}
          </option>
        ))}
      </select>
      <label htmlFor="table-quantity">الكمية</label>
      <input id="table-quantity" name="quantity" type="number" min="1" step="1" defaultValue="1" required />
      <p className="form-note">الصنف يتحفظ في الطابور ويخصم من المخزون على الديسكتوب.</p>
      <button className="primary-button full-button" type="submit"><Plus size={18} /> إضافة للطاولة</button>
    </form>
  )
}

function FinancialForm({
  mode, data, shiftReady, onSubmit,
}: {
  mode: 'payment' | 'expense' | 'advance' | 'withdrawal' | 'balance_add' | 'balance_withdraw'
  data: ViewData
  shiftReady: boolean
  onSubmit: (event: FormEvent<HTMLFormElement>) => void
}) {
  const sessions = entityRows(data, 'sessions').filter(isOpenSession)
  const orders = activeTabs(data)
  const products = productChoices(data)
  const [targetType, setTargetType] = useState<'session' | 'order'>('session')
  const [paymentMethod, setPaymentMethod] = useState('نقدي')
  const needsAmount = mode !== 'withdrawal'
  const noteLabel = mode === 'advance' ? 'سبب السلفة'
    : mode === 'withdrawal' ? 'ملاحظة السحب (اختياري)'
    : mode === 'expense' ? 'ملاحظة المصروف'
    : 'ملاحظة (اختياري)'
  return (
    <form className="stack-form" onSubmit={onSubmit}>
      {!shiftReady && <p className="blocked-hint">{SHIFT_REQUIRED} قبل تسجيل أي حركة مالية.</p>}
      {mode === 'payment' && <>
        <input type="hidden" name="target_type" value={targetType} />
        <label htmlFor="payment-target-type">التحصيل على</label>
        <select id="payment-target-type" value={targetType} onChange={(event) => setTargetType(event.target.value as 'session' | 'order')}>
          <option value="session">جلسة</option>
          <option value="order">طلب</option>
        </select>
        <label htmlFor="payment-target">اختر {targetType === 'session' ? 'الجلسة' : 'الطلب'}</label>
        <select id="payment-target" name="target_id" required defaultValue="">
          <option value="" disabled>اختر</option>
          {(targetType === 'session' ? sessions : orders).map((row) => (
            <option key={String(row.id)} value={String(row.id)}>{hallDeviceLabel(row)}</option>
          ))}
        </select>
        <label htmlFor="payment-method">طريقة الدفع</label>
        <select id="payment-method" name="payment_method" value={paymentMethod} onChange={(event) => setPaymentMethod(event.target.value)}>
          <option>نقدي</option><option>بطاقة</option><option>محفظة إلكترونية</option>
        </select>
      </>}
      {mode === 'withdrawal' && <>
        <label htmlFor="withdrawal-product">الصنف</label>
        <select id="withdrawal-product" name="product_id" required defaultValue="">
          <option value="" disabled>اختر الصنف</option>
          {products.map((row) => (
            <option key={String(row.id)} value={String(row.id)}>
              {String(row.name ?? 'منتج')} — متاح {formatNumber(asNumber(row.quantity), 0)}
            </option>
          ))}
        </select>
        <label htmlFor="withdrawal-quantity">الكمية</label>
        <input id="withdrawal-quantity" name="quantity" type="number" min="1" step="1" defaultValue="1" required />
      </>}
      {needsAmount && <>
        <label htmlFor="financial-amount">المبلغ</label>
        <input id="financial-amount" name="amount" type="number" min="0.01" step="0.01" required />
      </>}
      <label htmlFor="financial-note">{noteLabel}</label>
      <input id="financial-note" name="note" required={mode === 'expense' || mode === 'advance'} />
      {mode !== 'payment' && <input type="hidden" name="payment_method" value="" />}
      <p className="form-note warning-note">
        {mode === 'payment'
          ? 'التحصيل يُسجَّل دفعة على الجلسة ويُرسل للسحابة ثم للديسكتوب عند توفر الاتصال.'
          : mode === 'advance'
            ? 'السلفة تُسجل على صاحب الوردية الحالي وتُرسل للسحابة ثم للديسكتوب.'
            : mode === 'withdrawal'
              ? 'سحب الصنف يخصم من المخزون ويُرسل للسحابة ثم للديسكتوب.'
              : 'الحركة تُرسل عند توفر shift_id وuser_id من وردية ظهرت في المزامنة؛ وإلا تظهر في الطابور بسببها.'}
      </p>
      <button className="primary-button full-button" type="submit" disabled={!shiftReady}><Check size={18} /> حفظ كعملية منتظرة</button>
    </form>
  )
}

const OPERATION_LABELS: Record<string, string> = {
  session_open: 'فتح جلسة',
  session_close: 'إغلاق جلسة',
  order_add: 'إضافة طلب',
  order_update: 'تعديل طلب',
  order_cancel: 'إلغاء طلب',
  payment: 'تحصيل دفعة',
  expense_add: 'مصروف',
  device_add: 'إضافة جهاز',
  device_update: 'تعديل جهاز',
  device_delete: 'حذف جهاز',
  balance_add: 'إضافة رصيد',
  balance_withdraw: 'سحب رصيد',
  advance_add: 'سلفة',
  withdrawal_add: 'سحب صنف',
  product_add: 'إضافة منتج',
  product_update: 'تعديل منتج',
  product_delete: 'حذف منتج',
  table_open: 'فتح طاولة',
  table_order_add: 'إضافة صنف لطاولة',
  table_close: 'قفل حساب طاولة',
  customer_add: 'إضافة عميل',
  credit_charge: 'آجل',
  credit_payment: 'سداد آجل',
}

function operationAmount(operation: QueuedOperation): string | null {
  const amount = Number(operation.payload.amount)
  return Number.isFinite(amount) && amount > 0 ? formatMoney(amount) : null
}

function QueueScreen({
  queued, busy, onRetry, onSync,
}: {
  queued: QueuedOperation[]
  busy: boolean
  onRetry: (operation: QueuedOperation) => void
  onSync: () => void
}) {
  const waiting = queued.filter((operation) => !operation.ready)
  const failed = queued.filter((operation) => operation.ready && Boolean(operation.last_error))
  const ready = queued.filter((operation) => operation.ready && !operation.last_error)
  const ordered = [...waiting, ...failed, ...ready]
  return (
    <div className="queue-screen">
      <div className="queue-summary">
        <span className="queue-chip queue-chip-waiting">منتظر بيانات: {formatNumber(waiting.length, 0)}</span>
        <span className="queue-chip queue-chip-failed">فاشل: {formatNumber(failed.length, 0)}</span>
        <span className="queue-chip queue-chip-ready">جاهز: {formatNumber(ready.length, 0)}</span>
      </div>
      <p className="form-note">
        العمليات بتتكتب محليًا أولًا وبتُرسل لوحدها. لو العملية مرفوضة السبب ظاهر تحتها، و«إعادة المحاولة» بتجهّزها من
        بيانات المزامنة الحالية.
      </p>
      <button className="primary-button full-button" onClick={onSync} disabled={busy || !queued.length}>
        <RefreshCw size={17} className={busy ? 'spin' : ''} /> مزامنة الآن
      </button>
      {ordered.length === 0 ? (
        <EmptyState title="الطابور فاضي" text="كل العمليات وصلت للسحابة." />
      ) : (
        <div className="card-list queue-list">
          {ordered.map((operation) => {
            const reason = operation.last_error || operation.blocked_reason
            const state = !operation.ready ? 'waiting' : operation.last_error ? 'failed' : 'ready'
            const stateLabel = state === 'waiting' ? 'منتظر بيانات' : state === 'failed' ? 'فاشل' : 'جاهز للإرسال'
            const amount = operationAmount(operation)
            return (
              <article className={`card queue-card queue-card-${state}`} key={operation.op_id}>
                <div className="queue-card-head">
                  <div>
                    <strong>{OPERATION_LABELS[operation.kind] ?? operation.kind}</strong>
                    <span>{formatTime(operation.created_at)}</span>
                  </div>
                  <span className={`state-tag queue-state-${state}`}>{stateLabel}</span>
                </div>
                {amount && <strong className="queue-amount">{amount}</strong>}
                {reason && <p className="queue-reason">{reason}</p>}
                {(state === 'waiting' || state === 'failed') && (
                  <button
                    className="outline-button full-button"
                    onClick={() => onRetry(operation)}
                    disabled={busy}
                  >
                    <RefreshCw size={16} /> إعادة المحاولة
                  </button>
                )}
              </article>
            )
          })}
        </div>
      )}
    </div>
  )
}

function DialogShell({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  return (
    <div className="modal-backdrop" role="presentation" onMouseDown={(event) => {
      if (event.target === event.currentTarget) onClose()
    }}>
      <section className="modal-card" role="dialog" aria-modal="true" aria-labelledby="modal-title">
        <div className="modal-heading">
          <h2 id="modal-title">{title}</h2>
          <button className="icon-button" onClick={onClose} aria-label="إغلاق"><X size={19} /></button>
        </div>
        {children}
      </section>
    </div>
  )
}

function EventLine({ event }: { event: LocalEvent }) {
  const title = event.kind === 'payment' ? 'تحصيل' : event.kind === 'expense_add' ? 'مصروف' : event.kind
  const amount = asNumber(event.payload.amount)
  return (
    <div className="event-line">
      <div><strong>{title}</strong><span>{formatTime(event.created_at)}</span></div>
      <div className="event-value"><b>{formatMoney(amount)}</b><span>{event.state === 'waiting_context' ? 'منتظر بيانات الوردية' : event.state === 'synced' ? 'تمت المزامنة' : 'منتظر'}</span></div>
    </div>
  )
}

function FinanceActivity({
  data, kind, title, within = isToday,
}: { data: ViewData; kind: 'payment' | 'expense_add'; title: string; within?: (value: unknown) => boolean }) {
  const localEvents = data.events.filter((event) => event.kind === kind && within(event.created_at))
  const remoteRows = kind === 'payment'
    ? [
      ...entityRows(data, 'session_deposits').filter((row) => within(row.created_at))
        .map((row) => ({ id: `deposit:${row.id}`, label: 'دفعة جلسة', amount: asNumber(row.amount), created_at: String(row.created_at ?? '') })),
      ...entityRows(data, 'cash_movements').filter((row) => row.kind !== 'out' && within(row.created_at))
        .map((row) => ({ id: `movement:${row.id}`, label: String(row.reason || 'تحصيل'), amount: asNumber(row.amount), created_at: String(row.created_at ?? '') })),
      ...entityRows(data, 'sales').filter((row) => within(row.created_at))
        .map((row) => ({ id: `sale:${row.id}`, label: 'فاتورة', amount: asNumber(row.paid_amount), created_at: String(row.created_at ?? '') })),
    ]
    : entityRows(data, 'cash_movements').filter((row) => row.kind === 'out' && within(row.created_at))
      .map((row) => ({ id: `expense:${row.id}`, label: String(row.reason || 'مصروف'), amount: asNumber(row.amount), created_at: String(row.created_at ?? '') }))
  const hasEntries = localEvents.length > 0 || remoteRows.length > 0
  return (
    <section className="card recent-card">
      <div className="card-heading"><h2>{title}</h2><span>{localEvents.length + remoteRows.length}</span></div>
      {!hasEntries && <p className="empty-inline">لا توجد حركات مسجلة اليوم.</p>}
      {remoteRows.slice(0, 4).map((row) => (
        <div className="event-line" key={row.id}>
          <div><strong>{row.label}</strong><span>{formatTime(row.created_at)}</span></div>
          <div className="event-value"><b>{formatMoney(row.amount)}</b><span>من المزامنة</span></div>
        </div>
      ))}
      {localEvents.slice(0, 4).map((event) => <EventLine key={event.id} event={event} />)}
    </section>
  )
}

function EmptyState({ title, text }: { title: string; text: string }) {
  return <section className="empty-state"><span><Package size={24} /></span><strong>{title}</strong><p>{text}</p></section>
}

function ModeScreen({ onChoose }: { onChoose: (mode: AppMode) => void }) {
  return (
    <main className="mode-screen" dir="rtl">
      <div className="mode-orbs" aria-hidden="true"><span /><span /><span /></div>
      <section className="mode-card">
        <img src={`${import.meta.env.BASE_URL}logo.svg`} className="brand-logo mode-logo" alt="WE Gaming" />
        <p className="eyebrow">WE Gaming</p>
        <h1>إزاي تحب تكمل؟</h1>
        <p className="muted">نفس التطبيق لصاحب المكان وللعميل. اختار وضعك.</p>
        <div className="mode-choices">
          <button type="button" className="mode-choice mode-owner" onClick={() => onChoose('owner')}>
            <span className="mode-icon"><ShieldCheck size={25} /></span>
            <span><b>دخول صاحب المكان</b><small>كود الربط وكل شاشات الإدارة</small></span>
            <ChevronLeft size={20} />
          </button>
          <button type="button" className="mode-choice mode-customer" onClick={() => onChoose('customer')}>
            <span className="mode-icon"><CalendarClock size={25} /></span>
            <span><b>احجز أوضة</b><small>شوف المتاح، اختار الوقت، وابعت طلب</small></span>
            <ChevronLeft size={20} />
          </button>
        </div>
        <p className="developer-credit">Developed by Hossam Eldenary</p>
      </section>
    </main>
  )
}

function bookingStatusLabel(status: string): { text: string; tone: string } {
  if (status === 'approved') return { text: 'تمت الموافقة', tone: 'approved' }
  if (status === 'rejected') return { text: 'تم الرفض', tone: 'rejected' }
  if (status === 'cancelled') return { text: 'ملغي', tone: 'cancelled' }
  if (status === 'cancel_pending') return { text: 'جاري الإلغاء', tone: 'pending' }
  if (status === 'queued') return { text: 'منتظر الإرسال', tone: 'pending' }
  return { text: 'منتظر الموافقة', tone: 'pending' }
}

// رابط ملف الأندرويد. الملف متحطوط في public/wegaming.apk وبيتباع من نفس الموقع.
const APK_URL = '/wegaming.apk'

// المدد المتاحة للحجز: 1 ساعة / 1.5 ساعة / 2 ساعة / مفتوح (0 = من غير وقت نهاية).
function bookingDurationLabel(minutes: number): string {
  if (Number(minutes) === 0) return 'مفتوح'
  if (Number(minutes) === 90) return '1.5 ساعة'
  if (Number(minutes) === 120) return '2 ساعة'
  return '1 ساعة'
}

function AppleGlyph() {
  return (
    <svg viewBox="0 0 24 24" width="21" height="21" fill="currentColor" aria-hidden="true" focusable="false">
      <path d="M16.37 12.79c-.02-2.17 1.77-3.21 1.85-3.26-1.01-1.48-2.58-1.68-3.14-1.7-1.34-.14-2.61.79-3.29.79-.68 0-1.72-.77-2.83-.75-1.46.02-2.8.85-3.55 2.15-1.51 2.62-.39 6.5 1.09 8.63.72 1.04 1.58 2.21 2.71 2.17 1.09-.04 1.5-.7 2.82-.7 1.31 0 1.68.7 2.83.68 1.17-.02 1.91-1.06 2.63-2.11.83-1.21 1.17-2.38 1.19-2.44-.03-.01-2.28-.87-2.31-3.46ZM14.2 6.1c.6-.73 1-1.74.89-2.75-.86.04-1.9.57-2.52 1.29-.55.64-1.03 1.67-.9 2.66.96.07 1.94-.49 2.53-1.2Z" />
    </svg>
  )
}

function AndroidGlyph() {
  return (
    <svg viewBox="0 0 24 24" width="22" height="22" fill="currentColor" aria-hidden="true" focusable="false">
      <path d="M17.6 9.48l1.84-3.18a.38.38 0 0 0-.14-.52.38.38 0 0 0-.52.14l-1.86 3.22a11.4 11.4 0 0 0-9.84 0L5.22 5.92a.38.38 0 0 0-.52-.14.38.38 0 0 0-.14.52L6.4 9.48A10.8 10.8 0 0 0 1 18h22a10.8 10.8 0 0 0-5.4-8.52ZM7 15.25a1 1 0 1 1 0-2 1 1 0 0 1 0 2Zm10 0a1 1 0 1 1 0-2 1 1 0 0 1 0 2Z" />
    </svg>
  )
}

// نافذة تعليمات التثبيت: آيفون الأول وبعده أندرويد، كل واحد في كارت.
function InstallGuide({ onClose }: { onClose: () => void }) {
  const [dragY, setDragY] = useState(0)
  const touchStartY = useRef<number | null>(null)

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  return (
    <div className="install-overlay" role="presentation" onClick={onClose}>
      <div
        className="install-sheet"
        style={dragY ? { transform: `translateY(${dragY}px)` } : undefined}
        onClick={(event) => event.stopPropagation()}
        onTouchStart={(event) => { touchStartY.current = event.touches[0]?.clientY ?? null }}
        onTouchMove={(event) => {
          if (touchStartY.current === null) return
          const delta = (event.touches[0]?.clientY ?? touchStartY.current) - touchStartY.current
          setDragY(Math.max(0, delta))
        }}
        onTouchEnd={() => {
          if (dragY > 80) onClose()
          setDragY(0)
          touchStartY.current = null
        }}
      >
        <div className="install-sheet-inner" role="dialog" aria-modal="true" aria-labelledby="install-title">
          <div className="install-head">
            <h2 id="install-title">ثبّت التطبيق</h2>
            <button type="button" className="install-close" onClick={onClose} aria-label="إغلاق"><X size={17} /></button>
          </div>
          <div className="install-phone">
            <span className="install-phone-notch" aria-hidden="true" />
            <section className="install-card">
              <div className="install-platform-head">
                <span className="install-logo install-logo-apple"><AppleGlyph /></span>
                <h3>آيفون / آيباد</h3>
              </div>
              <ol className="install-steps">
                <li>افتح اللينك من سفاري</li>
                <li>اضغط زرار المشاركة</li>
                <li>إضافة إلى الشاشة الرئيسية</li>
              </ol>
            </section>
            <section className="install-card" style={{ animationDelay: '80ms' }}>
              <div className="install-platform-head">
                <span className="install-logo install-logo-android"><AndroidGlyph /></span>
                <h3>أندرويد</h3>
              </div>
              <ol className="install-steps">
                <li>نزّل الملف من الزرار اللي تحت</li>
                <li>افتحه، ولو طلب منك تسمح بالتثبيت، اسمح من الإعدادات</li>
              </ol>
              <a className="install-download" href={APK_URL} download="wegaming.apk">
                <Download size={17} /> نزّل التطبيق (APK)
              </a>
            </section>
          </div>
        </div>
      </div>
    </div>
  )
}

function defaultBookingStart(): string {
  const date = new Date(Date.now() + 60 * 60 * 1000)
  date.setMinutes(Math.ceil(date.getMinutes() / 15) * 15, 0, 0)
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60_000)
  return local.toISOString().slice(0, 16)
}

function CustomerApp({ onExit }: { onExit: () => void }) {
  const [profile, setProfile] = useState<CustomerProfile | null>(() => readCustomerProfile())
  const [name, setName] = useState(profile?.name ?? '')
  const [phone, setPhone] = useState(profile?.phone ?? '')
  const [rooms, setRooms] = useState<PublicRoom[]>([])
  const [requests, setRequests] = useState<QueuedBooking[]>([])
  const [remoteStatuses, setRemoteStatuses] = useState<BookingRow[]>([])
  const [roomId, setRoomId] = useState('')
  const [startAt, setStartAt] = useState(defaultBookingStart)
  const [minutes, setMinutes] = useState(60)
  const [busy, setBusy] = useState(false)
  const [loadingRooms, setLoadingRooms] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [installOpen, setInstallOpen] = useState(false)
  // الحجز مقفول لو الديسكتوب مش شغال — نفس الحساب اللي في شاشات المالك.
  const gateBranch = rooms[0]?.branch_id ?? readCachedRooms()[0]?.branch_id ?? null
  const { presence: desktopPresence } = useDesktopPresence(gateBranch)

  const reloadRequests = useCallback(async () => {
    const queued = await customerQueueRows()
    setRequests(queued)
    const refs = [...new Set([
      ...readTrackedBookingRefs(),
      ...queued.map((item) => String(item.payload.client_ref ?? item.op_id)),
    ])]
    if (!refs.length) {
      setRemoteStatuses([])
      return
    }
    try {
      const remote = await lookupBookings(refs)
      setRemoteStatuses(remote)
      for (const item of remote) {
        await setMeta(`booking_status:${item.client_ref}`, item.status)
      }
    } catch {
      setRemoteStatuses([])
    }
  }, [])

  useEffect(() => {
    let active = true
    void (async () => {
      try {
        const loaded = await fetchPublicRooms()
        if (!active) return
        setRooms(loaded)
        setRoomId((current) => current && loaded.some((room) => room.device_id === current)
          ? current : loaded[0]?.device_id ?? '')
      } catch (loadError) {
        // لو فيه أوض محفوظة من آخر فتح، نكمل بيها بدل ما نغطي الشاشة بخطأ الشبكة.
        if (active && readCachedRooms().length === 0) {
          setError(`تعذر تحميل الأوض المتاحة. ${friendlyError(loadError)}`)
        }
      } finally {
        if (active) setLoadingRooms(false)
      }
      try {
        if (navigator.onLine) await syncCustomerQueue()
        await refreshCustomerStatuses()
      } catch {
        // الطلبات المحفوظة تفضل في الطابور.
      }
      if (active) await reloadRequests()
    })()
    return () => { active = false }
  }, [reloadRequests])

  useEffect(() => {
    const timer = window.setInterval(() => {
      if (!navigator.onLine) return
      void syncCustomerQueue().then(() => refreshCustomerStatuses()).then(reloadRequests).catch(() => {})
    }, 20_000)
    return () => window.clearInterval(timer)
  }, [reloadRequests])

  async function saveProfile() {
    const cleanName = name.trim()
    const cleanPhone = phone.replace(/[^\d+]/g, '')
    if (cleanName.length < 2) {
      setError('اكتب اسمك.')
      return null
    }
    if (cleanPhone.length < 8) {
      setError('اكتب رقم تليفون صحيح.')
      return null
    }
    const next = { name: cleanName, phone: cleanPhone }
    saveCustomerProfile(next)
    setProfile(next)
    setError('')
    return next
  }

  async function submitRequest(event: FormEvent) {
    event.preventDefault()
    const saved = profile ?? await saveProfile()
    if (!saved) return
    const room = rooms.find((item) => item.device_id === roomId)
    if (!room) {
      setError('اختار أوضة متاحة.')
      return
    }
    const start = new Date(startAt)
    if (Number.isNaN(start.getTime()) || start.getTime() <= Date.now()) {
      setError('اختار وقتًا في المستقبل.')
      return
    }
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const clientRef = newId()
      trackBookingRef(clientRef)
      await enqueueOperation(buildBookingRequestOperation({
        branch_id: room.branch_id,
        device_id: room.device_id,
        client_ref: clientRef,
        name: saved.name,
        phone: saved.phone,
        start_at: start.toISOString(),
        minutes,
      }))
      await reloadRequests()
      setNotice('تم حفظ طلب الحجز. هيتبعت لما يكون فيه اتصال، وتقدر تتابع حالته هنا.')
      if (navigator.onLine) {
        await syncCustomerQueue()
        await refreshCustomerStatuses()
        await reloadRequests()
      }
    } catch (submitError) {
      setError(`تعذر حفظ الطلب: ${friendlyError(submitError)}`)
    } finally {
      setBusy(false)
    }
  }

  async function cancelRequest(request: QueuedBooking) {
    const clientRef = String(request.payload.client_ref ?? '')
    if (!clientRef) return
    setBusy(true)
    setError('')
    try {
      await enqueueOperation(buildBookingCancelOperation(clientRef))
      await reloadRequests()
      setNotice('تم تسجيل طلب الإلغاء. لن يتم قبل وقت الحجز.')
      if (navigator.onLine) await syncCustomerQueue()
      await refreshCustomerStatuses()
      await reloadRequests()
    } catch (cancelError) {
      setError(`تعذر إلغاء الطلب: ${friendlyError(cancelError)}`)
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="customer-shell" dir="rtl">
      <header className="customer-header">
        <button type="button" className="back-link" onClick={onExit}><ArrowRight size={15} /> تغيير الوضع</button>
        <div className="brand-lockup">
          <img src={`${import.meta.env.BASE_URL}logo.svg`} className="brand-logo" alt="" />
          <div><strong>WE Gaming</strong><span>حجز الأوض</span></div>
        </div>
        {profile && (
          <button type="button" className="customer-profile-chip" onClick={() => setProfile(null)}>
            {profile.name}
          </button>
        )}
      </header>

      <section className="customer-hero">
        <p className="eyebrow">احجز مكانك</p>
        <h1>اختار الأوضة والوقت</h1>
        <p>مفيش حساب ومفيش كود. الاسم ورقم التليفون بس.</p>
        <button type="button" className="install-open" onClick={() => setInstallOpen(true)}>
          <Smartphone size={16} /> ثبّت التطبيق
        </button>
      </section>

      {error && <div className="notice notice-error">{error}<button type="button" onClick={() => setError('')}><X size={15} /></button></div>}
      {notice && <div className="notice notice-success">{notice}<button type="button" onClick={() => setNotice('')}><X size={15} /></button></div>}

      {!profile && (
        <section className="card customer-register">
          <div className="card-heading"><h2>سجل بياناتك</h2><UserPlus size={18} /></div>
          <p className="muted">البيانات دي بتتبعت لصاحب المكان عشان يأكد الحجز.</p>
          <label>الاسم<input value={name} onChange={(event) => setName(event.target.value)} placeholder="اسمك" maxLength={60} /></label>
          <label>رقم التليفون<input value={phone} onChange={(event) => setPhone(event.target.value)} placeholder="01xxxxxxxxx" inputMode="tel" dir="ltr" maxLength={20} /></label>
          <button type="button" className="primary-button full-button" onClick={() => void saveProfile()} disabled={busy}>
            <Phone size={17} /> حفظ البيانات
          </button>
        </section>
      )}

      {!desktopPresence.online ? (
        <section className="customer-gate customer-locked" key="locked" role="status">
          <span className="customer-locked-icon"><Lock size={22} /></span>
          <h2>الحجز مقفول دلوقتي</h2>
          <p>بنفتح تاني أول ما المكان يبقى جاهز. لو محتاج أوضة حالاً، كلمنا.</p>
        </section>
      ) : (
      <div className="customer-gate" key="open">
      <section className="card customer-rooms-card">
        <div className="card-heading"><h2>الأوض المتاحة</h2><span>{formatNumber(rooms.length, 0)}</span></div>
        {loadingRooms && rooms.length === 0 && <p className="muted">جارٍ تحميل الأوض…</p>}
        {!loadingRooms && rooms.length === 0 && <p className="blocked-hint">لا توجد أوض متاحة الآن. جرّب تحديث الصفحة بعد قليل.</p>}
        <div className="customer-room-grid">
          {rooms.map((room) => (
            <button type="button" key={room.device_id}
              className={`customer-room ${roomId === room.device_id ? 'is-selected' : ''}`}
              onClick={() => setRoomId(room.device_id)}>
              <span className="customer-room-icon"><Gamepad2 size={19} /></span>
              <b>{room.name}</b>
              <small>{room.branch_name || 'الفرع'} · {room.category || 'أوضة'}</small>
            </button>
          ))}
        </div>
      </section>

      <form className="card customer-form" onSubmit={(event) => void submitRequest(event)}>
        <div className="card-heading"><h2>طلب حجز</h2><CalendarClock size={18} /></div>
        <div className="form-grid two">
          <label>وقت الحجز<input type="datetime-local" value={startAt} onChange={(event) => setStartAt(event.target.value)} required /></label>
          <label>المدة<select value={minutes} onChange={(event) => setMinutes(Number(event.target.value))}>
            <option value={60}>1 ساعة</option><option value={90}>1.5 ساعة</option><option value={120}>2 ساعة</option><option value={0}>مفتوح</option>
          </select></label>
        </div>
        <p className="muted customer-summary">
          {rooms.find((room) => room.device_id === roomId)?.name ?? 'اختار أوضة'} · {formatTime(startAt)} · {bookingDurationLabel(minutes)}
          {minutes === 0 && ' — من غير وقت نهاية، الجلسة تتقفل من الديسكتوب'}
        </p>
        <button type="submit" className="primary-button full-button" disabled={busy || !profile || !roomId}>
          <Send size={17} /> {busy ? 'جارٍ الحفظ…' : 'ابعت طلب الحجز'}
        </button>
      </form>
      </div>
      )}

      <section className="card customer-requests">
        <div className="card-heading">
          <h2>طلباتي</h2>
          <button type="button" className="outline-button" onClick={() => void (async () => {
            if (navigator.onLine) {
              await syncCustomerQueue().catch(() => {})
              await refreshCustomerStatuses().catch(() => {})
            }
            await reloadRequests()
          })()} disabled={busy}>
            <RefreshCw size={14} /> تحديث
          </button>
          <span>{formatNumber(requests.length, 0)}</span>
        </div>
        {requests.length === 0 && <p className="empty-inline">لسه مفيش طلبات. ابعت أول طلب.</p>}
        {[...new Set([
          ...readTrackedBookingRefs(),
          ...requests.map((item) => String(item.payload.client_ref ?? item.op_id)),
          ...remoteStatuses.map((item) => item.client_ref),
        ])].map((ref) => {
          const request = requests.find((item) => String(item.payload.client_ref ?? item.op_id) === ref)
          const remote = remoteStatuses.find((item) => item.client_ref === ref)
          const status = remote?.status ?? request?.status ?? 'queued'
          const label = bookingStatusLabel(status)
          const start = String(remote?.start_at ?? request?.payload.start_at ?? '')
          const minutes = Number(remote?.minutes ?? request?.payload.minutes ?? 60)
          const roomName = remote?.room_name || 'أوضة'
          const canCancel = !!request && status !== 'approved' && status !== 'rejected'
            && status !== 'cancelled' && request.kind !== 'booking_cancel'
            && Date.parse(start) > Date.now()
          return (
            <article className="customer-request" key={ref}>
              <div className="customer-request-main">
                <b>{String(request?.payload.name ?? profile?.name ?? '')}</b>
                <span>{roomName} · {formatTime(start)} · {bookingDurationLabel(minutes)}</span>
                <small>{request?.error ?? (remote ? 'تمت المزامنة' : 'محفوظ على الجهاز')}</small>
              </div>
              <span className={`booking-state ${label.tone}`}>{label.tone === 'approved' ? <CheckCircle2 size={14} /> : label.tone === 'rejected' ? <XCircle size={14} /> : <Clock3 size={14} />}{label.text}</span>
              {canCancel && <button type="button" className="outline-button" onClick={() => void cancelRequest(request)} disabled={busy}><Ban size={14} /> إلغاء</button>}
            </article>
          )
        })}
      </section>

      <footer className="customer-footer">
        <BadgeCheck size={16} /> طلبك بيوصل لصاحب المكان أول ما النت يرجع.
      </footer>

      {installOpen && <InstallGuide onClose={() => setInstallOpen(false)} />}
    </main>
  )
}
