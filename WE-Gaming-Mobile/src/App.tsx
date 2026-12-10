import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from 'react'
import {
  ArrowDownLeft, Bell, Boxes, Calculator, Check, ChevronLeft, CircleDollarSign,
  Clock3, Coins, Gamepad2, Home, LogOut, Minus, Package, Plus, ReceiptText, RefreshCw,
  Settings2, ShieldCheck, Smartphone, Table2, Timer, Users, Wallet, Wifi, WifiOff, X,
} from 'lucide-react'
import { activateDevice, explainCloudError, supabase, supabaseReady } from './supabase'
import {
  clearLocalDatabase, enqueueOperation, getIdentity, getLocalEvents, getMeta, getMirrorRows,
  getQueuedOperations, openLocalDatabase, saveSyncMetrics, setMeta, updateQueuedOperation,
} from './localDb'
import { createOperation, offsetIso, rowChange, temporaryId } from './operationFactory'
import { buildFinancialOperation, rebuildFinancialOperation } from './financialOps'
import { deviceTabItemSnapshot, deviceTabSnapshot, productQuantitySnapshot, sessionSnapshot } from './snapshotFactory'
import { readSyncSummary, runSync, testConnection } from './syncEngine'
import {
  cafeTableLabel, cafeTabTotal, currentCharge, elapsedSeconds, hallDeviceLabel,
  isOpenSession, isOpenTab, isToday, itemsOfTab,
  openShiftOf, rowsOf, saleOfTab, sessionPayments, sessionTabTotal, shiftLedger,
  shiftOwner, SHIFT_REQUIRED, summarize,
  topProducts, withinLastDays, withinShift, type Summary,
} from './insights'
import type { Entity, Identity, LocalEvent, MirrorRow, QueuedOperation, SyncSummary } from './types'

type Tab = 'home' | 'sessions' | 'orders' | 'inventory' | 'reports' | 'settings'
type Dialog = 'session' | 'order' | 'payment' | 'expense' | 'queue' | null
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
  const [identity, setIdentity] = useState<Identity | null>(null)
  const [data, setData] = useState<ViewData>(EMPTY_DATA)
  const [summary, setSummary] = useState<SyncSummary | null>(null)
  const [tab, setTab] = useState<Tab>('home')
  const [area, setArea] = useState<Area>('hall')
  const [dialog, setDialog] = useState<Dialog>(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [online, setOnline] = useState(navigator.onLine)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [activationCode, setActivationCode] = useState('')
  const [fontScale, setFontScale] = useState(1)
  const [darkMode, setDarkMode] = useState(true)
  const [branchLocation, setBranchLocation] = useState('')
  const [connectionText, setConnectionText] = useState('لم تتم المزامنة بعد')
  const syncInFlight = useRef(false)

  const reload = useCallback(async () => {
    const [rows, events, queued, syncSummary] = await Promise.all([
      getMirrorRows(),
      getLocalEvents(),
      getQueuedOperations(),
      readSyncSummary(),
    ])
    setData({ rows, events, queued })
    if (syncSummary) setSummary(syncSummary)
    const savedLocation = await getMeta<string>('branch_location')
    if (savedLocation !== null) setBranchLocation(String(savedLocation))
  }, [])

  const performSync = useCallback(async (connectionTest = false, fullPull = false) => {
    if (!navigator.onLine) {
      setConnectionText('غير متصل — محفوظ محليًا')
      return
    }
    if (syncInFlight.current) return
    syncInFlight.current = true
    setBusy(true)
    setError('')
    try {
      if (!(await getIdentity())) return
      const result = connectionTest ? await testConnection() : await runSync(fullPull)
      setSummary(result)
      const failureMessage = result.error ? friendlyError(result.error) : 'تعذر إكمال المزامنة.'
      setConnectionText(result.ok
        ? `الاتصال بالسحابة تمام — ${result.pushed} push، ${result.pulled} pull`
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
        const [savedIdentity, storedSummary, savedScale, savedDark] = await Promise.all([
          getIdentity(),
          readSyncSummary(),
          getMeta<number>('font_scale'),
          getMeta<boolean>('dark_mode'),
        ])
        if (!active) return
        if (typeof savedScale === 'number' && savedScale > 0) setFontScale(savedScale)
        if (typeof savedDark === 'boolean') setDarkMode(savedDark)
        setIdentity(savedIdentity)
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
  const shiftReady = openShift !== null
  const shift = useMemo(
    () => summarize(data.rows, withinShift(openShift)),
    [data.rows, openShift],
  )
  const pendingCount = summary?.pending ?? data.queued.length
  const connected = online && Boolean(summary?.ok)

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
    setNotice('')
    setError('')
    setTab('home')
    setBusy(false)
  }

  async function submitActivation(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      const linked = await activateDevice(activationCode)
      setIdentity(linked)
      setActivationCode('')
      setNotice(`تم ربط الجهاز بفرع ${branchLabel(linked)}.`)
      await reload()
      if (navigator.onLine) void performSync(false, true)
    } catch (activationError) {
      setError(friendlyError(activationError))
    } finally {
      setBusy(false)
      setLoading(false)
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

  async function closeSession(session: Record<string, unknown>) {
    if (!requireOpenShift()) return
    const now = new Date()
    const endedAt = offsetIso(now)
    const charge = Math.round(currentCharge(session) * 100) / 100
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
    kind: 'payment' | 'expense_add',
    event: FormEvent<HTMLFormElement>,
  ) {
    event.preventDefault()
    if (!requireOpenShift()) return
    const form = new FormData(event.currentTarget)
    const amount = Number(form.get('amount'))
    if (!Number.isFinite(amount) || amount <= 0) {
      setError('اكتب مبلغًا أكبر من صفر.')
      return
    }
    const payload: Record<string, unknown> = {
      amount,
      note: String(form.get('note') ?? '').trim(),
      payment_method: String(form.get('payment_method') ?? ''),
      target_type: String(form.get('target_type') ?? 'session'),
      target_id: String(form.get('target_id') ?? ''),
    }
    const operation = buildFinancialOperation(kind, payload, data.rows, identity)
    const message = operation.ready
      ? (kind === 'payment' ? 'تم حفظ التحصيل وسيُرسل للسحابة.' : 'تم حفظ المصروف وسيُرسل للسحابة.')
      : `حُفظ محليًا كعملية منتظرة: ${operation.blocked_reason ?? 'بانتظار بيانات الوردية.'}`
    await finishLocalOperation(operation, message)
  }

  async function retryOperation(operation: QueuedOperation) {
    setBusy(true)
    setError('')
    try {
      const rebuilt = rebuildFinancialOperation(operation, data.rows, identity)
      const prepared = operation.kind === 'payment' || operation.kind === 'expense_add'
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

  if (!identity) {
    return (
      <main className="login-screen">
        <section className="login-card">
          <img src={`${import.meta.env.BASE_URL}logo.svg`} className="brand-logo login-logo" alt="شعار WE Gaming" />
          <p className="eyebrow">إدارة مراكز الألعاب</p>
          <h1>WE Gaming</h1>
          <p className="muted login-copy">اربط جهازك بكود الفرع للبدء. يمكنك فتح التطبيق دون إنترنت بعد الربط.</p>
          <form onSubmit={submitActivation} className="stack-form">
            <label htmlFor="activation-code">كود التفعيل</label>
            <input
              id="activation-code"
              name="activation_code"
              value={activationCode}
              onChange={(event) => setActivationCode(event.target.value)}
              autoComplete="off"
              required
              dir="ltr"
              placeholder="XXXX-XXXX"
            />
            <button type="submit" className="primary-button full-button" disabled={busy || !supabaseReady()}>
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
    <main className="app-shell">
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
          <div className={`connection-pill ${connected ? 'is-online' : 'is-offline'}`}>
            <span className="status-dot" />
            <span>{connected ? 'متصل' : 'غير متصل'}</span>
          </div>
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
            pendingCount={pendingCount}
            busy={busy}
            onSync={() => void performSync(false, true)}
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
        {tab === 'inventory' && <InventoryScreen data={data} />}
        {tab === 'reports' && <ReportsScreen data={data} day={day} week={week} />}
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
            branchLocation={branchLocation}
            onSync={() => void performSync(false, true)}
            onTest={() => void performSync(true)}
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
          {dialog === 'queue' && (
            <QueueScreen
              queued={data.queued}
              busy={busy}
              onRetry={(operation) => void retryOperation(operation)}
              onSync={() => void performSync(false, true)}
            />
          )}
        </DialogShell>
      )}
    </main>
  )
}

function dialogTitle(dialog: Dialog): string {
  if (dialog === 'session') return 'فتح جلسة'
  if (dialog === 'order') return 'طلب جديد'
  if (dialog === 'payment') return 'تحصيل دفعة'
  if (dialog === 'queue') return 'طابور العمليات'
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
  data, shift, openShift, summary, connected, connectionText, pendingCount, busy, onSync, onOpen, onArea,
}: {
  data: ViewData
  shift: Summary
  openShift: Record<string, unknown> | null
  summary: SyncSummary | null
  connected: boolean
  connectionText: string
  pendingCount: number
  busy: boolean
  onSync: () => void
  onOpen: (dialog: Dialog) => void
  onArea: (area: Area) => void
}) {
  const shiftReady = openShift !== null
  const lastSync = summary?.last_pull_at || summary?.last_push_at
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
          <button className="icon-button sync-button" onClick={onSync} disabled={busy} aria-label="مزامنة الآن">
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
        {pendingCount > 0 && (
          <button type="button" className="outline-button full-button queue-open-button" onClick={() => onOpen('queue')}>
            عرض طابور العمليات والسبب
          </button>
        )}
      </section>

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
                    <b>{formatMoney(currentCharge(session) + orders)}</b>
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
  data, area, shiftReady, within, onArea, onOpen, onClose,
}: {
  data: ViewData
  area: Area
  shiftReady: boolean
  within: (value: unknown) => boolean
  onArea: (area: Area) => void
  onOpen: () => void
  onClose: (row: Record<string, unknown>) => void
}) {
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
          {openCafe.length === 0 ? (
            <EmptyState title="مفيش طاولات كافيه مفتوحة" text="الطاولات المفتوحة بتظهر بعد مزامنة فتح الطاولة من الديسكتوب." />
          ) : (
            <div className="card-list">
              {openCafe.map((tab) => {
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
                    {items.length === 0 ? <p className="empty-inline">لا توجد طلبات على الطاولة.</p> : (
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
                    <div className="tab-total">
                      <span>إجمالي حساب الطاولة</span>
                      <strong>{formatMoney(cafeTabTotal(data.rows, tab.id))}</strong>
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
          <p className="report-note">فـتح وإغلاق طاولات الكافيه بيتم من برنامج الكمبيوتر؛ الموبايل بيعرض الحساب والطلبات فقط.</p>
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

function ReportsScreen({ data, day, week }: { data: ViewData; day: Summary; week: Summary }) {
  const [section, setSection] = useState<'reports' | 'accounts'>('reports')
  const orderedProducts = topProducts(data.rows)
  const shifts = shiftLedger(data.rows)
  const todayMovements = rowsOf(data.rows, 'cash_movements')
    .filter((row) => isToday(row.created_at))
    .sort((left, right) => String(right.created_at).localeCompare(String(left.created_at)))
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
  branchLocation, onSync, onTest, onFontScale, onDarkMode, onSaveBranchLocation, onOpenQueue, onSignOut,
}: {
  identity: Identity
  openShift: Record<string, unknown> | null
  summary: SyncSummary | null
  pendingCount: number
  busy: boolean
  connectionText: string
  fontScale: number
  darkMode: boolean
  branchLocation: string
  onSync: () => void
  onTest: () => void
  onFontScale: (value: number) => void
  onDarkMode: (value: boolean) => void
  onSaveBranchLocation: (value: string) => void
  onOpenQueue: () => void
  onSignOut: () => void
}) {
  const [locationDraft, setLocationDraft] = useState(branchLocation)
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
        <SettingsRow label="الإصدار" value="2.5.7 beta" />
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

function FinancialForm({
  mode, data, shiftReady, onSubmit,
}: {
  mode: 'payment' | 'expense'
  data: ViewData
  shiftReady: boolean
  onSubmit: (event: FormEvent<HTMLFormElement>) => void
}) {
  const sessions = entityRows(data, 'sessions').filter(isOpenSession)
  const orders = activeTabs(data)
  const [targetType, setTargetType] = useState<'session' | 'order'>('session')
  const [paymentMethod, setPaymentMethod] = useState('نقدي')
  return (
    <form className="stack-form" onSubmit={onSubmit}>
      {!shiftReady && <p className="blocked-hint">{SHIFT_REQUIRED} قبل تسجيل التحصيل أو المصروف.</p>}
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
      {mode === 'expense' && <label htmlFor="expense-note">ملاحظة المصروف</label>}
      {mode === 'expense' && <input id="expense-note" name="note" required />}
      <label htmlFor="financial-amount">المبلغ</label>
      <input id="financial-amount" name="amount" type="number" min="0.01" step="0.01" required />
      {mode === 'payment' && <label htmlFor="payment-note">ملاحظة <span className="muted">(اختياري)</span></label>}
      {mode === 'payment' && <input id="payment-note" name="note" />}
      {mode === 'expense' && <input type="hidden" name="payment_method" value="" />}
      <p className="form-note warning-note">
        {mode === 'payment'
          ? 'التحصيل يُسجَّل دفعة على الجلسة ويُرسل للسحابة ثم للديسكتوب عند توفر الاتصال.'
          : 'المصروف يُرسل عند توفر shift_id وuser_id من وردية ظهرت في المزامنة؛ وإلا يظهر في الطابور بسببه.'}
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
