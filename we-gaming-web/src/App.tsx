import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from 'react'
import {
  ArrowDownLeft, ArrowLeft, Bell, Boxes, Building2, ChevronDown, CircleHelp, Clock3,
  Gamepad2, LayoutDashboard, Languages, Link2, LogOut, Menu, Moon, Package, QrCode,
  RefreshCw, Shield, SlidersHorizontal, Smartphone, UserRound, Vibrate, Volume2, Wifi,
} from 'lucide-react'
import { createClient, type Session, type SupabaseClient } from '@supabase/supabase-js'
import './App.css'

type Branch = { id: string; name: string; is_active: boolean }
type Device = {
  id: string
  branch_id: string
  name: string
  category: string
  hourly_rate_cents: number
  maintenance: boolean
  is_active: boolean
}
type GameSession = {
  id: string
  branch_id: string
  device_id: string
  customer_name: string
  status: 'running' | 'paused' | 'ended' | 'cancelled'
  started_at: string
  accumulated_seconds: number
  charge_cents: number
}
type Product = {
  id: string
  branch_id: string
  name: string
  quantity: number
  purchase_price_cents: number
  selling_price_cents: number
  track_stock: boolean
  is_active: boolean
}
type Section =
  | 'dashboard' | 'branches' | 'branchDetails' | 'sessions' | 'finance'
  | 'reports' | 'inventory' | 'scanner' | 'notifications' | 'users' | 'settings' | 'profile'
type Language = 'ar' | 'en'
type Identity = { id: string; email: string | null }
type ConnectionState = 'online' | 'offline' | 'syncing' | 'failed' | 'unconfigured'
type DashboardCache = {
  identity: Identity
  savedAt: string
  branches: Branch[]
  devices: Device[]
  sessions: GameSession[]
  products: Product[]
}

const OFFLINE_CACHE_KEY = 'wg-dashboard-cache-v1'

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function validDashboardCache(value: unknown): DashboardCache | null {
  if (!isRecord(value) || !isRecord(value.identity) || !Array.isArray(value.branches)
    || !Array.isArray(value.devices) || !Array.isArray(value.sessions) || !Array.isArray(value.products)
    || typeof value.savedAt !== 'string' || !Number.isFinite(Date.parse(value.savedAt))) return null
  const identity = value.identity
  if (typeof identity.id !== 'string' || (identity.email !== null && typeof identity.email !== 'string')) return null
  const branches = value.branches.filter((item): item is Branch => isRecord(item)
    && typeof item.id === 'string' && typeof item.name === 'string' && typeof item.is_active === 'boolean')
  const devices = value.devices.filter((item): item is Device => isRecord(item)
    && typeof item.id === 'string' && typeof item.branch_id === 'string' && typeof item.name === 'string'
    && typeof item.category === 'string' && typeof item.hourly_rate_cents === 'number'
    && typeof item.maintenance === 'boolean' && typeof item.is_active === 'boolean')
  const sessions = value.sessions.filter((item): item is GameSession => isRecord(item)
    && typeof item.id === 'string' && typeof item.branch_id === 'string' && typeof item.device_id === 'string'
    && typeof item.customer_name === 'string' && ['running', 'paused', 'ended', 'cancelled'].includes(String(item.status))
    && typeof item.started_at === 'string' && Number.isFinite(Date.parse(item.started_at))
    && typeof item.accumulated_seconds === 'number' && typeof item.charge_cents === 'number')
  const products = value.products.filter((item): item is Product => isRecord(item)
    && typeof item.id === 'string' && typeof item.branch_id === 'string' && typeof item.name === 'string'
    && typeof item.quantity === 'number' && typeof item.purchase_price_cents === 'number'
    && typeof item.selling_price_cents === 'number' && typeof item.track_stock === 'boolean'
    && typeof item.is_active === 'boolean')
  if (branches.length !== value.branches.length || devices.length !== value.devices.length
    || sessions.length !== value.sessions.length || products.length !== value.products.length) return null
  return {
    identity: { id: identity.id, email: identity.email },
    savedAt: value.savedAt,
    branches, devices, sessions, products,
  }
}

function readDashboardCache(): DashboardCache | null {
  try {
    const stored = localStorage.getItem(OFFLINE_CACHE_KEY)
    return stored ? validDashboardCache(JSON.parse(stored)) : null
  } catch {
    return null
  }
}

function writeDashboardCache(cache: DashboardCache): boolean {
  try {
    localStorage.setItem(OFFLINE_CACHE_KEY, JSON.stringify(cache))
    return true
  } catch {
    return false
  }
}

function clearDashboardCache() {
  try {
    localStorage.removeItem(OFFLINE_CACHE_KEY)
  } catch {
    // Local cache cleanup must not prevent signing out.
  }
}

function createConfiguredSupabase(): SupabaseClient | null {
  const urlValue = import.meta.env.VITE_SUPABASE_URL?.trim()
  const anonKey = import.meta.env.VITE_SUPABASE_ANON_KEY?.trim()
  if (!urlValue || !anonKey || /your-project|replace-with/i.test(`${urlValue} ${anonKey}`)) return null
  try {
    const url = new URL(urlValue)
    const localDevelopment = ['localhost', '127.0.0.1'].includes(url.hostname)
    if ((!localDevelopment && url.protocol !== 'https:') || (localDevelopment && !['http:', 'https:'].includes(url.protocol))
      || url.username || url.password) return null
    return createClient(url.toString(), anonKey)
  } catch {
    return null
  }
}

const supabase = createConfiguredSupabase()

const content = {
  ar: {
    brandSub: 'إدارة مراكز الألعاب', workspace: 'مساحة العمل', overview: 'الرئيسية',
    branches: 'الفروع', branchDetails: 'تفاصيل الفرع', sessions: 'الأجهزة والجلسات',
    finance: 'الإدارة المالية', reports: 'التقارير', inventory: 'المخزون',
    scanner: 'ماسح QR', notifications: 'الإشعارات', users: 'المستخدمون والصلاحيات',
    settings: 'الإعدادات', profile: 'الملف الشخصي', liveOverview: 'لوحة المتابعة',
    allBranches: 'كل الفروع', todayRevenue: 'رسوم الجلسات اليوم', activeSessions: 'الجلسات النشطة',
    locations: 'الفروع المتاحة', inventoryUnits: 'وحدات المخزون', sessionActivity: 'نشاط الجلسات',
    lastSevenDays: 'آخر ٧ أيام', recentSessions: 'الجلسات الأخيرة', devices: 'الأجهزة',
    currentBranch: 'الفرع المحدد', allDevices: 'كل الأجهزة', available: 'متاح',
    inUse: 'قيد الاستخدام', paused: 'متوقفة مؤقتًا', maintenance: 'صيانة',
    noBranches: 'لا توجد فروع مرتبطة بهذا الحساب.', noDevices: 'لا توجد أجهزة مسجلة لهذا الفرع.',
    noSessions: 'لا توجد جلسات خلال هذه الفترة.', noProducts: 'لا توجد منتجات مسجلة.',
    loading: 'جارٍ تحميل بيانات الحساب…', retry: 'إعادة المحاولة', refresh: 'تحديث البيانات',
    dataError: 'تعذر تحميل بيانات الحساب', connection: 'اتصال البيانات',
    connected: 'متصل', disconnected: 'غير متصل', branchPicker: 'اختيار الفرع',
    connectionOnline: 'متصل', connectionOffline: 'غير متصل', connectionSyncing: 'جارٍ التحديث',
    connectionFailed: 'فشل الاتصال', connectionUnconfigured: 'الخدمة غير متاحة',
    offlineMessage: 'تعذر الاتصال الآن. نعرض آخر بيانات محفوظة على هذا الجهاز إن وُجدت.',
    unconfiguredMessage: 'لا تتوفر بيانات سحابية لهذا التطبيق حاليًا. حاول مرة أخرى لاحقًا.',
    noLocalData: 'لا توجد بيانات محفوظة على هذا الجهاز بعد.',
    lastSaved: 'آخر تحديث محفوظ', cachedData: 'بيانات محفوظة — قد لا تكون الأحدث',
    branchCount: 'عدد الفروع', roomsCount: 'الأجهزة النشطة', productsCount: 'المنتجات النشطة',
    rate: 'سعر الساعة', charge: 'الرسوم المسجلة', startedAt: 'وقت البدء',
    customer: 'العميل', product: 'المنتج', quantity: 'الكمية', noStockTracking: 'غير متابع',
    unavailable: 'غير متاح حاليًا', unavailableTitle: 'هذه الميزة غير مفعّلة بعد',
    unavailableDetail: 'بيانات هذه الوظيفة غير متاحة حاليًا، ولم نعرض بيانات تجريبية.',
    financeUnavailable: 'لا توجد جداول معاملات أو فواتير مالية في مخطط قاعدة البيانات الحالي.',
    reportsNote: 'هذا الملخص مبني على رسوم الجلسات المسجلة فقط، ولا يمثل المبيعات أو صافي الإيرادات.',
    usersUnavailable: 'جدول المستخدمين موجود، لكن لا توجد سياسة قراءة أو واجهة لإدارة الأعضاء والصلاحيات.',
    notificationsUnavailable: 'لا يوجد مصدر إشعارات في مخطط قاعدة البيانات الحالي.',
    scannerUnavailable: 'مسح QR يحتاج إلى تكامل كاميرا ورمز/مسار QR لم يتم توفيره.',
    settingsTitle: 'تفضيلات العرض', language: 'لغة الواجهة', arabic: 'العربية',
    english: 'English', account: 'الحساب', signOut: 'تسجيل الخروج', profileTitle: 'ملف الحساب',
    signedInAs: 'مسجل الدخول باسم', userId: 'معرّف المستخدم', loginTitle: 'تسجيل الدخول',
    loginSub: 'سجّل الدخول للوصول إلى لوحة إدارة الفروع.', email: 'البريد الإلكتروني',
    password: 'كلمة المرور', signIn: 'دخول آمن', signingIn: 'جارٍ تسجيل الدخول…',
    loginError: 'تعذر تسجيل الدخول', emptyState: 'لا توجد بيانات لعرضها بعد.',
    active: 'نشط', inactive: 'غير نشط', selected: 'محدد', chooseBranch: 'اختر فرعًا لعرض أجهزته وجلساته.',
    recorded: 'رسوم مسجلة', hours: 'س', appMenu: 'القائمة', closeMenu: 'إغلاق القائمة',
    welcome: 'مرحبا بك مرة أخرى', welcomeFirst: 'مرحبا', dashboardCaption: 'ملخص تشغيلي من بيانات الفروع',
    sessionsRecorded: 'جلسة مسجلة', noActivity: 'لا توجد رسوم جلسات مسجلة في هذه الفترة.',
    status: 'الحالة', category: 'الفئة', noCustomer: 'بدون اسم عميل',
  },
  en: {
    brandSub: 'Gaming venue management', workspace: 'Workspace', overview: 'Overview',
    branches: 'Branches', branchDetails: 'Branch details', sessions: 'Devices & sessions',
    finance: 'Finance', reports: 'Reports', inventory: 'Inventory', scanner: 'QR scanner',
    notifications: 'Notifications', users: 'Users & permissions', settings: 'Settings',
    profile: 'Profile', liveOverview: 'Dashboard', allBranches: 'All branches',
    todayRevenue: 'Session charges today', activeSessions: 'Active sessions',
    locations: 'Available branches', inventoryUnits: 'Inventory units',
    sessionActivity: 'Session activity', lastSevenDays: 'Last 7 days',
    recentSessions: 'Recent sessions', devices: 'Devices', currentBranch: 'Selected branch',
    allDevices: 'All devices', available: 'Available', inUse: 'In use', paused: 'Paused',
    maintenance: 'Maintenance', noBranches: 'No branches are linked to this account.',
    noDevices: 'No devices are registered for this branch.', noSessions: 'No sessions in this period.',
    noProducts: 'No products are registered.', loading: 'Loading account data…',
    retry: 'Try again', refresh: 'Refresh data', dataError: 'Could not load account data',
    connection: 'Data connection',     connected: 'Connected', disconnected: 'Disconnected',
    connectionOnline: 'Online', connectionOffline: 'Offline', connectionSyncing: 'Syncing',
    connectionFailed: 'Sync failed', connectionUnconfigured: 'Service unavailable',
    offlineMessage: 'Could not connect. Showing the most recently saved data on this device, if available.',
    unconfiguredMessage: 'Cloud data is not available for this app right now. Please try again later.',
    noLocalData: 'There is no saved data on this device yet.',
    lastSaved: 'Last saved', cachedData: 'Saved data — may be out of date',
    branchPicker: 'Select branch', branchCount: 'Branches', roomsCount: 'Active devices',
    productsCount: 'Active products', rate: 'Hourly rate', charge: 'Recorded charges',
    startedAt: 'Started at', customer: 'Customer', product: 'Product', quantity: 'Quantity',
    noStockTracking: 'Not tracked', unavailable: 'Currently unavailable',
    unavailableTitle: 'This feature is not enabled yet',
    unavailableDetail: 'Data for this feature is not available right now. No sample data is shown.',
    financeUnavailable: 'The current database schema has no transaction or financial invoice tables.',
    reportsNote: 'This summary uses recorded session charges only; it does not represent sales or net revenue.',
    usersUnavailable: 'A users table exists, but there is no read policy or interface for member and permission management.',
    notificationsUnavailable: 'The current database schema has no notification source.',
    scannerUnavailable: 'QR scanning needs camera integration and a QR code flow that have not been provided.',
    settingsTitle: 'Display preferences', language: 'Interface language', arabic: 'العربية',
    english: 'English', account: 'Account', signOut: 'Sign out', profileTitle: 'Account profile',
    signedInAs: 'Signed in as', userId: 'User ID', loginTitle: 'Sign in',
    loginSub: 'Sign in to access your branch management dashboard.', email: 'Email',
    password: 'Password', signIn: 'Secure sign in', signingIn: 'Signing in…',
    loginError: 'Sign in failed', emptyState: 'Nothing to show yet.',
    active: 'Active', inactive: 'Inactive', selected: 'Selected',
    chooseBranch: 'Choose a branch to view its devices and sessions.',
    recorded: 'Recorded charges', hours: 'h', appMenu: 'Menu', closeMenu: 'Close menu',
    welcome: 'Welcome back', welcomeFirst: 'Welcome', dashboardCaption: 'An operational summary from branch data',
    sessionsRecorded: 'sessions recorded', noActivity: 'No session charges recorded during this period.',
    status: 'Status', category: 'Category', noCustomer: 'No customer name',
  },
} as const

const navigation: { id: Section; key: keyof typeof content.ar; icon: typeof LayoutDashboard }[] = [
  { id: 'dashboard', key: 'overview', icon: LayoutDashboard },
  { id: 'branches', key: 'branches', icon: Building2 },
  { id: 'sessions', key: 'sessions', icon: Gamepad2 },
  { id: 'finance', key: 'finance', icon: ArrowDownLeft },
  { id: 'reports', key: 'reports', icon: SlidersHorizontal },
  { id: 'inventory', key: 'inventory', icon: Boxes },
  { id: 'scanner', key: 'scanner', icon: QrCode },
  { id: 'notifications', key: 'notifications', icon: Bell },
  { id: 'users', key: 'users', icon: Shield },
  { id: 'settings', key: 'settings', icon: SlidersHorizontal },
]

const startOfDay = (date: Date) => new Date(date.getFullYear(), date.getMonth(), date.getDate())
const money = (cents: number, language: Language) =>
  new Intl.NumberFormat(language === 'ar' ? 'ar-EG' : 'en-US', {
    style: 'currency', currency: 'EGP', maximumFractionDigits: 0,
  }).format(cents / 100)
const formatDate = (value: string, language: Language) =>
  new Intl.DateTimeFormat(language === 'ar' ? 'ar-EG' : 'en-GB', {
    day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit',
  }).format(new Date(value))
const formatDuration = (seconds: number) => {
  const totalMinutes = Math.max(0, Math.floor(seconds / 60))
  const hours = Math.floor(totalMinutes / 60)
  const minutes = totalMinutes % 60
  return `${String(hours).padStart(2, '0')}:${String(minutes).padStart(2, '0')}`
}

function App() {
  const [language, setLanguage] = useState<Language>(() => localStorage.getItem('wg-language') === 'en' ? 'en' : 'ar')
  const t = content[language]
  const [initialCache] = useState(readDashboardCache)
  const [user, setUser] = useState<Identity | null>(() => !supabase ? initialCache?.identity ?? null : null)
  const [authReady, setAuthReady] = useState(!supabase)
  const [now, setNow] = useState(() => initialCache ? Date.parse(initialCache.savedAt) : 0)
  const [section, setSection] = useState<Section>('dashboard')
  const [selectedBranchId, setSelectedBranchId] = useState('')
  const [branches, setBranches] = useState<Branch[]>(() => !supabase ? initialCache?.branches ?? [] : [])
  const [devices, setDevices] = useState<Device[]>(() => !supabase ? initialCache?.devices ?? [] : [])
  const [sessions, setSessions] = useState<GameSession[]>(() => !supabase ? initialCache?.sessions ?? [] : [])
  const [products, setProducts] = useState<Product[]>(() => !supabase ? initialCache?.products ?? [] : [])
  const [loading, setLoading] = useState(false)
  const [dataError, setDataError] = useState('')
  const [hasCachedData, setHasCachedData] = useState(() => !supabase && Boolean(initialCache))
  const [lastUpdatedAt, setLastUpdatedAt] = useState<string | null>(() => !supabase ? initialCache?.savedAt ?? null : null)
  const [connectionState, setConnectionState] = useState<ConnectionState>(() => {
    if (!supabase) return navigator.onLine ? 'unconfigured' : 'offline'
    return navigator.onLine ? 'syncing' : 'offline'
  })
  const [loginError, setLoginError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const dataRequest = useRef(0)
  // أول دخول بيقول «مرحبا»، وأي دخول بعد كده «مرحبا بك مرة أخرى».
  // الحالة محفوظة في localStorage عشان تفضل بعد الريفريش.
  const [returningVisit] = useState(() => localStorage.getItem('wg-welcome-seen') === '1')
  const welcomeLabel = returningVisit ? t.welcome : t.welcomeFirst

  useEffect(() => {
    if (user) localStorage.setItem('wg-welcome-seen', '1')
  }, [user])

  const setLocale = (locale: Language) => {
    localStorage.setItem('wg-language', locale)
    setLanguage(locale)
    document.documentElement.lang = locale
    document.documentElement.dir = locale === 'ar' ? 'rtl' : 'ltr'
  }

  const clearVisibleData = () => {
    setBranches([])
    setDevices([])
    setSessions([])
    setProducts([])
    setHasCachedData(false)
    setLastUpdatedAt(null)
    setNow(0)
  }

  const restoreCachedData = (identity: Identity) => {
    const cached = readDashboardCache()
    if (!cached || cached.identity.id !== identity.id) {
      clearVisibleData()
      return
    }
    setBranches(cached.branches)
    setDevices(cached.devices)
    setSessions(cached.sessions)
    setProducts(cached.products)
    setHasCachedData(true)
    setLastUpdatedAt(cached.savedAt)
    setNow(Date.parse(cached.savedAt))
  }

  useEffect(() => {
    document.documentElement.lang = language
    document.documentElement.dir = language === 'ar' ? 'rtl' : 'ltr'
  }, [language])

  useEffect(() => {
    if (!supabase) {
      return
    }
    let active = true
    supabase.auth.getSession().then(({ data }) => {
      if (!active) return
      const sessionUser = data.session?.user
      const identity = sessionUser ? { id: sessionUser.id, email: sessionUser.email ?? null } : null
      setUser(identity)
      if (identity) restoreCachedData(identity)
      else clearVisibleData()
      setConnectionState(!navigator.onLine ? 'offline' : identity ? 'syncing' : 'online')
      setAuthReady(true)
    }).catch(() => {
      if (!active) return
      if (!navigator.onLine && initialCache) {
        setUser(initialCache.identity)
        restoreCachedData(initialCache.identity)
        setConnectionState('offline')
      } else {
        setConnectionState(navigator.onLine ? 'failed' : 'offline')
      }
      setAuthReady(true)
    })
    const { data: { subscription } } = supabase.auth.onAuthStateChange((_event, session: Session | null) => {
      const identity = session?.user
        ? { id: session.user.id, email: session.user.email ?? null }
        : null
      setUser(identity)
      if (identity) restoreCachedData(identity)
      else clearVisibleData()
      setAuthReady(true)
      setLoginError('')
      if (!identity) dataRequest.current += 1
    })
    return () => {
      active = false
      subscription.unsubscribe()
    }
  }, [initialCache])

  const loadData = useCallback(async () => {
    if (!supabase || !user) {
      setConnectionState(supabase ? 'offline' : 'unconfigured')
      return
    }
    if (!navigator.onLine) {
      setConnectionState('offline')
      return
    }
    const requestId = ++dataRequest.current
    setLoading(true)
    setDataError('')
    setConnectionState('syncing')
    const since = new Date()
    since.setDate(since.getDate() - 7)
    try {
      const [branchResult, deviceResult, activeSessionResult, recentSessionResult, productResult] = await Promise.all([
        supabase.from('branches').select('id,name,is_active').eq('is_active', true).order('name'),
        supabase.from('devices').select('id,branch_id,name,category,hourly_rate_cents,maintenance,is_active').eq('is_active', true).order('name'),
        supabase.from('sessions').select('id,branch_id,device_id,customer_name,status,started_at,accumulated_seconds,charge_cents')
          .in('status', ['running', 'paused']).order('started_at', { ascending: false }),
        supabase.from('sessions').select('id,branch_id,device_id,customer_name,status,started_at,accumulated_seconds,charge_cents')
          .gte('started_at', since.toISOString()).order('started_at', { ascending: false }).limit(500),
        supabase.from('products').select('id,branch_id,name,quantity,purchase_price_cents,selling_price_cents,track_stock,is_active')
          .eq('is_active', true).order('name'),
      ])
      const failure = [branchResult.error, deviceResult.error, activeSessionResult.error, recentSessionResult.error, productResult.error]
        .find((error) => error !== null)
      if (failure) throw failure
      if (requestId !== dataRequest.current) return
      setBranches(branchResult.data ?? [])
      setDevices(deviceResult.data ?? [])
      const sessionsById = new Map<string, GameSession>()
      for (const session of [...(recentSessionResult.data ?? []), ...(activeSessionResult.data ?? [])]) {
        sessionsById.set(session.id, session)
      }
      setSessions([...sessionsById.values()])
      setProducts(productResult.data ?? [])
      const savedAt = new Date().toISOString()
      setNow(Date.parse(savedAt))
      const cacheSaved = writeDashboardCache({
        identity: user,
        savedAt,
        branches: branchResult.data ?? [],
        devices: deviceResult.data ?? [],
        sessions: [...sessionsById.values()],
        products: productResult.data ?? [],
      })
      setHasCachedData(true)
      setLastUpdatedAt(cacheSaved ? savedAt : null)
      setSelectedBranchId((current) => current && (branchResult.data ?? []).some((branch) => branch.id === current)
        ? current : '')
      setConnectionState('online')
    } catch {
      if (requestId === dataRequest.current) {
        setDataError(t.dataError)
        setConnectionState(navigator.onLine ? 'failed' : 'offline')
      }
    } finally {
      if (requestId === dataRequest.current) setLoading(false)
    }
  }, [user, t.dataError])

  useEffect(() => {
    if (!user) return
    let cancelled = false
    void Promise.resolve().then(() => {
      if (!cancelled) return loadData()
      return undefined
    })
    return () => {
      cancelled = true
      dataRequest.current += 1
    }
  }, [user, loadData])

  useEffect(() => {
    const onOffline = () => setConnectionState('offline')
    const onOnline = () => {
      if (supabase && user) void loadData()
      else if (!supabase) setConnectionState('unconfigured')
      else setConnectionState('online')
    }
    window.addEventListener('offline', onOffline)
    window.addEventListener('online', onOnline)
    return () => {
      window.removeEventListener('offline', onOffline)
      window.removeEventListener('online', onOnline)
    }
  }, [user, loadData])

  useEffect(() => {
    if (!user) return
    const onVisible = () => {
      if (document.visibilityState === 'visible' && navigator.onLine) void loadData()
    }
    document.addEventListener('visibilitychange', onVisible)
    return () => document.removeEventListener('visibilitychange', onVisible)
  }, [user, loadData])

  useEffect(() => {
    if (!user) return
    const refreshTimer = window.setInterval(() => { void loadData() }, 60_000)
    return () => window.clearInterval(refreshTimer)
  }, [user, loadData])

  const selectedBranch = branches.find((branch) => branch.id === selectedBranchId)
  const visibleBranches = useMemo(
    () => selectedBranchId ? branches.filter((branch) => branch.id === selectedBranchId) : branches,
    [branches, selectedBranchId],
  )
  const visibleBranchIds = new Set(visibleBranches.map((branch) => branch.id))
  const visibleDevices = devices.filter((device) => visibleBranchIds.has(device.branch_id))
  const visibleSessions = sessions.filter((session) => visibleBranchIds.has(session.branch_id))
  const visibleProducts = products.filter((product) => visibleBranchIds.has(product.branch_id))
  const todaysRevenue = visibleSessions
    .filter((session) => new Date(session.started_at) >= startOfDay(new Date()))
    .reduce((sum, session) => sum + session.charge_cents, 0)
  const totalStock = visibleProducts.filter((product) => product.track_stock)
    .reduce((sum, product) => sum + product.quantity, 0)
  const sessionsById = new Map(visibleSessions.map((session) => [session.id, session]))

  const onLogin = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!supabase) {
      setLoginError(t.unconfiguredMessage)
      return
    }
    setSubmitting(true)
    setLoginError('')
    try {
      const { error } = await supabase.auth.signInWithPassword({ email: email.trim(), password })
      if (error) {
        setLoginError(t.loginError)
        setConnectionState(navigator.onLine ? 'failed' : 'offline')
      }
    } catch {
      setLoginError(t.loginError)
      setConnectionState(navigator.onLine ? 'failed' : 'offline')
    } finally {
      setSubmitting(false)
    }
  }

  const signOut = async () => {
    if (supabase) {
      const { error } = await supabase.auth.signOut()
      if (error) {
        setLoginError(t.loginError)
        return
      }
    } else {
      setUser(null)
      clearVisibleData()
    }
    clearDashboardCache()
  }

  const navigate = (next: Section) => {
    setSection(next)
    setSidebarOpen(false)
  }

  const connectionLabel = connectionState === 'online' ? t.connectionOnline
    : connectionState === 'syncing' ? t.connectionSyncing
      : connectionState === 'failed' ? t.connectionFailed
        : connectionState === 'unconfigured' ? t.connectionUnconfigured : t.connectionOffline
  const hasContentToShow = (!loading || hasCachedData) && (!dataError || hasCachedData)

  if (!authReady) {
    return <div className="boot-screen"><img src="/w-gaming-logo.svg" alt="W Gaming" /><span className="loading-orb" /></div>
  }

  if (!supabase && !user) {
    return <div className="service-unavailable" dir={language === 'ar' ? 'rtl' : 'ltr'}>
      <div className="service-unavailable-card">
        <img src="/w-gaming-logo.svg" alt="W Gaming" />
        <span className="connection-card"><Wifi size={16} /><strong>{connectionLabel}</strong></span>
        <h1>{connectionState === 'offline' ? t.offlineMessage : t.unconfiguredMessage}</h1>
        <p>{t.noLocalData}</p>
        <button className="button primary" onClick={() => window.location.reload()}><RefreshCw size={16} />{t.retry}</button>
        <button className="button subtle" onClick={() => setLocale(language === 'ar' ? 'en' : 'ar')}>
          <Languages size={17} />{language === 'ar' ? t.english : t.arabic}
        </button>
      </div>
    </div>
  }

  if (!user) {
    return <div className="auth-screen">
      <form className="auth-card" onSubmit={onLogin}>
        <div className="auth-brand auth-brand-centered">
          <img src="/we-gaming-hand-controller.svg" alt="WE Gaming" />
          <strong>WE Gaming</strong>
        </div>
        <div className="auth-icon"><Shield size={22} /></div>
        <p className="eyebrow">{welcomeLabel}</p>
        <h1>{t.loginTitle}</h1>
        <p className="muted">{t.loginSub}</p>
        <div className="login-connection" role="status"><Wifi size={15} />
          {navigator.onLine ? t.connectionOnline : t.connectionOffline}
        </div>
        <label>{t.email}<input type="email" autoComplete="username" required value={email} onChange={(event) => setEmail(event.target.value)} dir="ltr" /></label>
        <label>{t.password}<input type="password" autoComplete="current-password" required value={password} onChange={(event) => setPassword(event.target.value)} dir="ltr" /></label>
        {loginError && <p className="inline-error" role="alert">{loginError}</p>}
        <button className="button primary full-width" type="submit" disabled={submitting}>
          <Shield size={17} />{submitting ? t.signingIn : t.signIn}
        </button>
        <button className="locale-link" type="button" onClick={() => setLocale(language === 'ar' ? 'en' : 'ar')}>
          <Languages size={16} />{language === 'ar' ? t.english : t.arabic}
        </button>
        <p className="auth-developer">Developed by Hossam Eldenary</p>
      </form>
    </div>
  }

  const pageTitle = section === 'branchDetails' ? t.branchDetails : t[navigation.find((item) => item.id === section)?.key ?? 'overview']

  return <div className="app-shell">
    {sidebarOpen && <button className="sidebar-backdrop" aria-label={t.closeMenu} onClick={() => setSidebarOpen(false)} />}
    <aside className={`sidebar ${sidebarOpen ? 'sidebar-open' : ''}`}>
      <div className="brand-lockup"><img src="/w-gaming-logo.svg" alt="W Gaming" /></div>
      <div className="nav-caption">{t.workspace}</div>
      <nav className="side-nav" aria-label={t.appMenu}>
        {navigation.map(({ id, key, icon: Icon }) => <button key={id}
          className={`nav-item ${section === id || (id === 'branches' && section === 'branchDetails') ? 'nav-active' : ''}`}
          onClick={() => navigate(id)}>
          <Icon size={18} strokeWidth={1.8} /><span>{t[key]}</span>
          {id === 'notifications' && <span className="nav-tag">{t.unavailable}</span>}
        </button>)}
      </nav>
      <div className="sidebar-bottom">
        <div className="connection-card">
          <span className="connection-icon"><Wifi size={16} /></span>
          <span><small>{t.connection}</small><strong>{connectionLabel}</strong></span>
          <i className={`status-light ${connectionState === 'online' ? '' : 'offline'}`} />
        </div>
        <button className={`nav-item ${section === 'profile' ? 'nav-active' : ''}`} onClick={() => navigate('profile')}>
          <UserRound size={18} strokeWidth={1.8} /><span>{t.profile}</span>
        </button>
      </div>
    </aside>

    <main className="main-area">
      <header className="topbar">
        <button className="mobile-menu button icon-only" aria-label={t.appMenu} onClick={() => setSidebarOpen(true)}><Menu size={20} /></button>
        <div className="heading-block">
          <p className="eyebrow">{section === 'dashboard' ? t.liveOverview : t.workspace}</p>
          <h1>{pageTitle}</h1>
        </div>
        <div className="top-actions">
          <label className="branch-select-wrap">
            <Building2 size={16} />
            <select aria-label={t.branchPicker} value={selectedBranchId} onChange={(event) => setSelectedBranchId(event.target.value)}>
              <option value="">{t.allBranches}</option>
              {branches.map((branch) => <option key={branch.id} value={branch.id}>{branch.name}</option>)}
            </select>
            <ChevronDown size={15} />
          </label>
          <button className="button icon-only language-button" aria-label={t.language} onClick={() => setLocale(language === 'ar' ? 'en' : 'ar')}>
            <Languages size={18} />
          </button>
          <button className="profile-chip" onClick={() => navigate('profile')} aria-label={t.profile}>
            <span className="profile-avatar">{(user.email ?? 'WG').slice(0, 1).toUpperCase()}</span>
            <span className="profile-email">{user.email}</span>
          </button>
        </div>
      </header>

      <div className="content-area">
        {connectionState !== 'online' && <div className="alert error-alert" role="status">
          <CircleHelp size={18} /><div><strong>{connectionLabel}</strong>
            <span>{dataError || (connectionState === 'unconfigured' ? t.unconfiguredMessage : t.offlineMessage)}</span>
            {lastUpdatedAt && <small>{t.lastSaved}: {formatDate(lastUpdatedAt, language)} · {t.cachedData}</small>}
          </div>
          {connectionState !== 'unconfigured' && <button className="button subtle" onClick={() => void loadData()} disabled={loading || !navigator.onLine}>
            <RefreshCw size={16} />{t.retry}
          </button>}
        </div>}
        {loading && <div className="loading-banner"><span className="loading-orb" />{t.loading}</div>}
        {!loading && !dataError && branches.length === 0 && <div className="alert empty-alert"><Building2 size={20} /><span>{t.noBranches}</span></div>}

        {hasContentToShow && section === 'dashboard' && <Dashboard
          t={{ ...t, welcome: welcomeLabel }} branchCount={visibleBranches.length} devices={visibleDevices} sessions={visibleSessions}
          products={visibleProducts} revenue={todaysRevenue} stock={totalStock} onNavigate={navigate}
          language={language} sessionsById={sessionsById} now={now} connectionLabel={connectionLabel}
        />}
        {hasContentToShow && section === 'branches' && <BranchesPage
          t={t} branches={branches} devices={devices} sessions={sessions}
          onOpen={(id) => { setSelectedBranchId(id); navigate('branchDetails') }}
        />}
        {hasContentToShow && section === 'branchDetails' && <BranchDetails
          t={t} branch={selectedBranch} devices={visibleDevices} sessions={visibleSessions}
          onChoose={() => navigate('branches')} language={language} sessionsById={sessionsById} now={now}
        />}
        {hasContentToShow && section === 'sessions' && <SessionsPage
          t={t} devices={visibleDevices} sessions={visibleSessions} branches={branches} language={language} now={now}
        />}
        {hasContentToShow && section === 'inventory' && <InventoryPage t={t} products={visibleProducts} branches={branches} />}
        {hasContentToShow && section === 'reports' && <ReportsPage t={t} sessions={visibleSessions} language={language} />}
        {hasContentToShow && section === 'finance' && <UnavailablePage t={t} title={t.finance} detail={t.financeUnavailable} />}
        {hasContentToShow && section === 'scanner' && <UnavailablePage t={t} title={t.scanner} detail={t.scannerUnavailable} />}
        {hasContentToShow && section === 'notifications' && <UnavailablePage t={t} title={t.notifications} detail={t.notificationsUnavailable} />}
        {hasContentToShow && section === 'users' && <UnavailablePage t={t} title={t.users} detail={t.usersUnavailable} />}
        {hasContentToShow && section === 'settings' && <SettingsPage t={t} language={language} setLocale={setLocale} user={user} branchId={selectedBranchId} branches={branches} />}
        {hasContentToShow && section === 'profile' && <ProfilePage t={t} user={user} onSignOut={signOut} />}
      </div>
      <footer className="app-footer">
        <span>W GAMING <i /> {t.dashboardCaption}</span>
        <button className="button subtle refresh-button" onClick={() => void loadData()} disabled={loading}>
          <RefreshCw size={15} className={loading ? 'spinning' : ''} />{t.refresh}
        </button>
      </footer>
    </main>
    <nav className="mobile-bottom-nav" aria-label={t.appMenu}>
      {([
        ['dashboard', t.overview, LayoutDashboard],
        ['branches', t.branches, Building2],
        ['sessions', t.sessions, Gamepad2],
        ['inventory', t.inventory, Package],
        ['profile', t.profile, UserRound],
      ] as const).map(([id, label, Icon]) => <button key={id}
        className={section === id || (id === 'branches' && section === 'branchDetails') ? 'bottom-nav-active' : ''}
        onClick={() => navigate(id)}>
        <Icon size={18} strokeWidth={1.8} /><span>{label}</span>
      </button>)}
    </nav>
  </div>
}

type Copy = { [Key in keyof typeof content.ar]: string }
type DashboardProps = {
  t: Copy
  branchCount: number
  devices: Device[]
  sessions: GameSession[]
  products: Product[]
  revenue: number
  stock: number
  onNavigate: (section: Section) => void
  language: Language
  sessionsById: Map<string, GameSession>
  now: number
  connectionLabel: string
}

function Dashboard({ t, branchCount, devices, sessions, products, revenue, stock, onNavigate, language, sessionsById, now, connectionLabel }: DashboardProps) {
  const activeCount = sessions.filter((session) => session.status === 'running' || session.status === 'paused').length
  const recent = [...sessions].sort((a, b) => b.started_at.localeCompare(a.started_at)).slice(0, 5)
  return <>
    <div className="welcome-row">
      <div><p className="eyebrow">{t.welcome}</p><h2>{t.dashboardCaption}</h2></div>
      <span className={`live-pill ${connectionLabel === t.connectionOnline ? '' : 'stale'}`}><i />{connectionLabel}</span>
    </div>
    <section className="metric-grid" aria-label={t.overview}>
      <MetricCard icon={<ArrowDownLeft size={18} />} label={t.todayRevenue} value={money(revenue, language)} caption={t.recorded} tone="violet" />
      <MetricCard icon={<Gamepad2 size={18} />} label={t.activeSessions} value={String(activeCount)} caption={t.sessionsRecorded} tone="green" />
      <MetricCard icon={<Building2 size={18} />} label={t.locations} value={String(branchCount)} caption={t.branchCount} tone="blue" />
      <MetricCard icon={<Package size={18} />} label={t.inventoryUnits} value={String(stock)} caption={`${products.length} ${t.productsCount.toLowerCase()}`} tone="amber" />
    </section>
    <section className="panel dashboard-panel">
      <div className="panel-heading">
        <div><p className="eyebrow">{t.liveOverview}</p><h2>{t.sessions}</h2></div>
        <button className="button outline" onClick={() => onNavigate('sessions')}>{t.allDevices}<ArrowLeft size={15} /></button>
      </div>
      {devices.length === 0
        ? <EmptyState icon={<Gamepad2 size={22} />} text={t.noDevices} />
        : <div className="device-grid">{devices.slice(0, 6).map((device) => {
          const current = [...sessionsById.values()].find((session) => session.device_id === device.id && (session.status === 'running' || session.status === 'paused'))
          return <DeviceCard key={device.id} t={t} device={device} session={current} language={language} now={now} />
        })}</div>}
    </section>
    <section className="panel recent-panel">
      <div className="panel-heading"><div><p className="eyebrow">{t.lastSevenDays}</p><h2>{t.recentSessions}</h2></div></div>
      {recent.length === 0 ? <EmptyState icon={<Clock3 size={21} />} text={t.noSessions} /> :
        <div className="table-scroll"><table><thead><tr>
          <th>{t.devices}</th><th>{t.customer}</th><th>{t.startedAt}</th><th>{t.status}</th><th>{t.charge}</th>
        </tr></thead><tbody>{recent.map((session) => {
          const device = devices.find((entry) => entry.id === session.device_id)
          return <tr key={session.id}><td className="strong-cell">{device?.name ?? '—'}</td>
            <td>{session.customer_name || t.noCustomer}</td><td>{formatDate(session.started_at, language)}</td>
            <td><StatusBadge t={t} status={session.status} /></td><td>{money(session.charge_cents, language)}</td></tr>
        })}</tbody></table></div>}
    </section>
  </>
}

function MetricCard({ icon, label, value, caption, tone }: { icon: ReactNode; label: string; value: string; caption: string; tone: string }) {
  return <article className={`metric-card tone-${tone}`}><div className="metric-top"><span className="metric-icon">{icon}</span><span className="metric-label">{label}</span></div>
    <strong className="metric-value">{value}</strong><span className="metric-caption">{caption}</span></article>
}

function DeviceCard({ t, device, session, language, now }: { t: Copy; device: Device; session?: GameSession; language: Language; now: number }) {
  const status = device.maintenance ? 'maintenance' : session?.status ?? 'available'
  const statusLabel = status === 'maintenance' ? t.maintenance : status === 'running' ? t.inUse : status === 'paused' ? t.paused : t.available
  const duration = session
    ? formatDuration(Number(session.accumulated_seconds) + (session.status === 'running' ? Math.max(0, now - new Date(session.started_at).getTime()) / 1000 : 0))
    : null
  return <article className={`device-card device-${status}`}>
    <div className="device-card-top"><span className={`device-symbol ${status}`}><Gamepad2 size={18} /></span>
      <span className={`status-badge ${status}`}><i />{statusLabel}</span></div>
    <h3>{device.name}</h3><p className="device-category">{device.category || t.devices}</p>
    <div className="device-card-bottom">
      {duration ? <span><Clock3 size={14} />{duration}</span> : <span>{t.rate}</span>}
      <strong>{money(device.hourly_rate_cents, language)}<small> / {t.hours}</small></strong>
    </div>
  </article>
}

function BranchesPage({ t, branches, devices, sessions, onOpen }: {
  t: Copy; branches: Branch[]; devices: Device[]; sessions: GameSession[]; onOpen: (id: string) => void
}) {
  if (!branches.length) return <EmptyState icon={<Building2 size={22} />} text={t.noBranches} />
  return <section className="branch-grid">{branches.map((branch) => {
    const branchDevices = devices.filter((device) => device.branch_id === branch.id)
    const activeCount = sessions.filter((session) => session.branch_id === branch.id && (session.status === 'running' || session.status === 'paused')).length
    return <button className="branch-card" key={branch.id} onClick={() => onOpen(branch.id)}>
      <div className="branch-card-head"><span className="branch-symbol"><Building2 size={20} /></span><span className="branch-status"><i />{branch.is_active ? t.active : t.inactive}</span></div>
      <h2>{branch.name}</h2>
      <div className="branch-stats"><span><small>{t.roomsCount}</small><strong>{branchDevices.length}</strong></span>
        <span><small>{t.activeSessions}</small><strong>{activeCount}</strong></span></div>
      <span className="branch-open">{t.branchDetails}<ArrowLeft size={15} /></span>
    </button>
  })}</section>
}

function BranchDetails({ t, branch, devices, sessions, onChoose, language, sessionsById, now }: {
  t: Copy; branch?: Branch; devices: Device[]; sessions: GameSession[]; onChoose: () => void
  language: Language; sessionsById: Map<string, GameSession>; now: number
}) {
  if (!branch) return <div className="panel choose-branch"><Building2 size={24} /><p>{t.chooseBranch}</p><button className="button primary" onClick={onChoose}>{t.branches}</button></div>
  const branchSessions = sessions.filter((session) => session.branch_id === branch.id)
  return <><div className="branch-detail-hero"><span className="branch-symbol"><Building2 size={22} /></span><div><p className="eyebrow">{t.currentBranch}</p><h2>{branch.name}</h2></div>
    <span className="branch-status"><i />{branch.is_active ? t.active : t.inactive}</span></div>
    <section className="metric-grid compact-grid">
      <MetricCard icon={<Gamepad2 size={17} />} label={t.roomsCount} value={String(devices.length)} caption={t.devices} tone="blue" />
      <MetricCard icon={<Clock3 size={17} />} label={t.activeSessions} value={String(branchSessions.filter((s) => s.status === 'running' || s.status === 'paused').length)} caption={t.sessions} tone="green" />
    </section>
    <section className="panel"><div className="panel-heading"><div><p className="eyebrow">{branch.name}</p><h2>{t.devices}</h2></div></div>
      {devices.length ? <div className="device-grid">{devices.map((device) => <DeviceCard key={device.id} t={t} device={device} session={[...sessionsById.values()].find((s) => s.device_id === device.id && (s.status === 'running' || s.status === 'paused'))} language={language} now={now} />)}</div>
        : <EmptyState icon={<Gamepad2 size={22} />} text={t.noDevices} />}
    </section>
  </>
}

function SessionsPage({ t, devices, sessions, branches, language, now }: {
  t: Copy; devices: Device[]; sessions: GameSession[]; branches: Branch[]; language: Language; now: number
}) {
  const active = sessions.filter((session) => session.status === 'running' || session.status === 'paused')
  if (!active.length) return <EmptyState icon={<Gamepad2 size={22} />} text={t.noSessions} />
  return <section className="device-grid session-grid">{active.map((session) => {
    const device = devices.find((entry) => entry.id === session.device_id)
    const branch = branches.find((entry) => entry.id === session.branch_id)
    const elapsed = Number(session.accumulated_seconds) + (session.status === 'running' ? Math.max(0, now - new Date(session.started_at).getTime()) / 1000 : 0)
    return <article className="session-card" key={session.id}>
      <div className="session-card-head"><span className="device-symbol"><Gamepad2 size={19} /></span><StatusBadge t={t} status={session.status} /></div>
      <h2>{device?.name ?? '—'}</h2><p>{branch?.name ?? '—'}</p>
      <div className="session-info"><span>{t.customer}</span><strong>{session.customer_name || t.noCustomer}</strong></div>
      <div className="session-info"><span>{t.startedAt}</span><strong>{formatDate(session.started_at, language)}</strong></div>
      <div className="session-card-foot"><span><Clock3 size={15} />{formatDuration(elapsed)}</span><strong>{money(session.charge_cents, language)}</strong></div>
    </article>
  })}</section>
}

function InventoryPage({ t, products, branches }: { t: Copy; products: Product[]; branches: Branch[] }) {
  if (!products.length) return <EmptyState icon={<Package size={22} />} text={t.noProducts} />
  return <section className="panel inventory-panel"><div className="panel-heading"><div><p className="eyebrow">{t.inventory}</p><h2>{products.length} {t.productsCount}</h2></div></div>
    <div className="table-scroll"><table><thead><tr><th>{t.product}</th><th>{t.branches}</th><th>{t.quantity}</th><th>{t.status}</th></tr></thead>
      <tbody>{products.map((product) => <tr key={product.id}><td className="strong-cell">{product.name}</td>
        <td>{branches.find((branch) => branch.id === product.branch_id)?.name ?? '—'}</td>
        <td>{product.track_stock ? product.quantity : '—'}</td>
        <td><span className={`stock-state ${product.track_stock ? 'tracked' : ''}`}><i />{product.track_stock ? t.active : t.noStockTracking}</span></td></tr>)}</tbody>
    </table></div>
  </section>
}

function ReportsPage({ t, sessions, language }: { t: Copy; sessions: GameSession[]; language: Language }) {
  const daily = Array.from({ length: 7 }, (_, index) => {
    const date = new Date()
    date.setDate(date.getDate() - (6 - index))
    const day = startOfDay(date)
    const nextDay = new Date(day)
    nextDay.setDate(nextDay.getDate() + 1)
    const entries = sessions.filter((session) => {
      const started = new Date(session.started_at)
      return started >= day && started < nextDay
    })
    return { day, cents: entries.reduce((sum, session) => sum + session.charge_cents, 0), count: entries.length }
  })
  const maximum = Math.max(0, ...daily.map((entry) => entry.cents))
  const recorded = daily.reduce((sum, entry) => sum + entry.cents, 0)
  return <><div className="report-note"><CircleHelp size={17} /><span>{t.reportsNote}</span></div>
    <section className="panel report-panel"><div className="panel-heading"><div><p className="eyebrow">{t.lastSevenDays}</p><h2>{t.sessionActivity}</h2></div>
      <strong className="report-total">{money(recorded, language)}</strong></div>
      {sessions.length === 0 ? <EmptyState icon={<Clock3 size={22} />} text={t.noActivity} /> :
        <div className="chart" role="img" aria-label={`${t.sessionActivity}: ${money(recorded, language)}`}>
          {daily.map((entry) => <div className="chart-column" key={entry.day.toISOString()}>
            <span className="chart-value">{entry.cents ? money(entry.cents, language) : ''}</span>
            <div className="chart-track"><span style={{ height: `${maximum ? Math.max(entry.cents > 0 ? 8 : 2, entry.cents / maximum * 100) : 2}%` }} /></div>
            <span className="chart-label">{new Intl.DateTimeFormat(language === 'ar' ? 'ar-EG' : 'en-GB', { weekday: 'short' }).format(entry.day)}</span>
            <small>{entry.count} {t.sessionsRecorded}</small>
          </div>)}
        </div>}
    </section>
  </>
}

function UnavailablePage({ t, title, detail }: { t: Copy; title: string; detail: string }) {
  return <div className="unavailable-card"><div className="unavailable-icon"><CircleHelp size={23} /></div>
    <span className="eyebrow">{title}</span><h2>{t.unavailableTitle}</h2><p>{detail}</p>
    <span className="schema-note">{t.unavailableDetail}</span></div>
}

type MobilePreferences = {
  notifications: boolean
  vibrateOnSave: boolean
  fontSize: string
  darkMode: boolean
  orientation: string
  sound: boolean
}

const MOBILE_SETTINGS_KEY = 'wg-mobile-settings-v1'
const MOBILE_SETTINGS_DEFAULTS: MobilePreferences = {
  notifications: true,
  vibrateOnSave: false,
  fontSize: 'normal',
  darkMode: true,
  orientation: 'auto',
  sound: true,
}

type BranchConfigRow = {
  branch_id: string
  settings: Record<string, unknown> | null
  updated_at: string | null
}

function SettingsPage({
  t, language, setLocale, user, branchId, branches,
}: {
  t: Copy
  language: Language
  setLocale: (locale: Language) => void
  user: Identity
  branchId: string
  branches: Branch[]
}) {
  const copy = language === 'ar' ? {
    account: 'الحساب', sync: 'المزامنة', display: 'العرض', about: 'عن التطبيق',
    link: 'ربط المحل', code: 'كود الربط أو التفعيل', connect: 'ربط',
    offline: 'غير متصل', localOnly: 'الإعدادات محلية فقط؛ الاتصال بالمزامنة السحابية غير مفعّل على الموبايل.',
    lastSync: 'آخر محاولة ربط', noAttempt: 'لم تتم محاولة بعد',
    notifications: 'الإشعارات', vibrate: 'الاهتزاز عند الحفظ', font: 'حجم الخط',
    dark: 'الوضع الليلي', orientation: 'اتجاه الشاشة', sound: 'الصوت',
    small: 'صغير', normal: 'متوسط', large: 'كبير', auto: 'تلقائي',
    portrait: 'عمودي', landscape: 'أفقي', saved: 'تم حفظ الكود على هذا الجهاز فقط.',
    version: 'الإصدار', developer: 'Developed by Hossam Eldenary',
    config: 'بيانات المكان', place: 'اسم المكان على الفاتورة', phone: 'هاتف الفاتورة',
    priceMulti: 'سعر المالتي', priceVisit: 'سعر المباراة', priceSingle: 'سعر الفردي',
    staff: 'المستخدمون والصلاحيات', staffEmpty: 'مفيش مستخدمين في النسخة اللي وصلت.',
    allPerms: 'كل الصلاحيات', perms: 'صلاحية', inactive: 'موقوف', active: 'نشط',
    readOnly: 'البيانات دي بتتعدل من برنامج الكمبيوتر بس، وبتظهر هنا للقراءة بعد المزامنة.',
    configEmpty: 'لسه ما وصلتش إعدادات المكان. شغّل المزامنة من برنامج الكمبيوتر.',
    configUnavailable: 'جدول إعدادات المكان مش موجود على السحابة. شغّل ملف الـ migration الأول.',
    updated: 'آخر تحديث',
  } : {
    account: 'Account', sync: 'Sync', display: 'Display', about: 'About the app',
    link: 'Link shop', code: 'Shop link or activation code', connect: 'Link',
    offline: 'Offline', localOnly: 'Settings are stored locally; cloud sync is not enabled on mobile.',
    lastSync: 'Last link attempt', noAttempt: 'No attempt yet',
    notifications: 'Notifications', vibrate: 'Vibrate on save', font: 'Font size',
    dark: 'Night mode', orientation: 'Screen orientation', sound: 'Sound',
    small: 'Small', normal: 'Normal', large: 'Large', auto: 'Auto',
    portrait: 'Portrait', landscape: 'Landscape', saved: 'Code saved on this device only.',
    version: 'Version', developer: 'Developed by Hossam Eldenary',
    config: 'Place configuration', place: 'Place name on the invoice', phone: 'Invoice phone',
    priceMulti: 'Multi rate', priceVisit: 'Match rate', priceSingle: 'Single rate',
    staff: 'Staff and permissions', staffEmpty: 'No staff in the synced copy.',
    allPerms: 'All permissions', perms: 'permissions', inactive: 'Stopped', active: 'Active',
    readOnly: 'These values are edited on the desktop program only. They appear here read-only after sync.',
    configEmpty: 'No place configuration has arrived yet. Run a sync from the desktop program.',
    configUnavailable: 'The place configuration table is missing in the cloud. Run the migration file first.',
    updated: 'Last update',
  }
  const [preferences, setPreferences] = useState<MobilePreferences>(() => {
    try {
      const saved = localStorage.getItem(MOBILE_SETTINGS_KEY)
      return saved ? { ...MOBILE_SETTINGS_DEFAULTS, ...JSON.parse(saved) } : MOBILE_SETTINGS_DEFAULTS
    } catch {
      return MOBILE_SETTINGS_DEFAULTS
    }
  })
  const [configRows, setConfigRows] = useState<BranchConfigRow[]>([])
  const [configState, setConfigState] = useState<'loading' | 'ready' | 'empty' | 'missing'>('loading')

  useEffect(() => {
    if (!supabase) {
      setConfigState('empty')
      return
    }
    let active = true
    supabase
      .from('branch_config')
      .select('branch_id,settings,updated_at')
      .then(({ data, error }) => {
        if (!active) return
        if (error) {
          setConfigRows([])
          setConfigState('missing')
          return
        }
        const rows = (data ?? []) as BranchConfigRow[]
        setConfigRows(rows)
        setConfigState(rows.length ? 'ready' : 'empty')
      })
    return () => { active = false }
  }, [])

  const visibleConfig = configRows.filter((row) => !branchId || row.branch_id === branchId)
  const [shopCode, setShopCode] = useState(() => localStorage.getItem('wg-mobile-shop-code') ?? '')
  const [lastLinkAttempt, setLastLinkAttempt] = useState(() => localStorage.getItem('wg-mobile-link-attempt') ?? '')
  const [linkMessage, setLinkMessage] = useState('')

  useEffect(() => {
    localStorage.setItem(MOBILE_SETTINGS_KEY, JSON.stringify(preferences))
  }, [preferences])

  const setPreference = <K extends keyof MobilePreferences,>(key: K, value: MobilePreferences[K]) => {
    setPreferences((current) => ({ ...current, [key]: value }))
  }

  const saveLinkCode = () => {
    if (!shopCode.trim()) {
      setLinkMessage(language === 'ar' ? 'اكتب كود الربط أولًا.' : 'Enter a shop link code first.')
      return
    }
    const attemptedAt = new Date().toISOString()
    localStorage.setItem('wg-mobile-shop-code', shopCode.trim())
    localStorage.setItem('wg-mobile-link-attempt', attemptedAt)
    setLastLinkAttempt(attemptedAt)
    setLinkMessage(copy.saved)
  }

  return <section className="panel settings-panel settings-page" style={{ fontSize: preferences.fontSize === 'small' ? '12px' : preferences.fontSize === 'large' ? '16px' : '14px' }}>
    <div className="panel-heading"><div><p className="eyebrow">{t.settings}</p><h2>{t.settingsTitle}</h2></div></div>

    <section className="settings-section">
      <h3><UserRound size={17} />{copy.account}</h3>
      <div className="setting-row"><div><UserRound size={18} /><span><strong>{t.account}</strong><small>{user.email}</small></span></div></div>
    </section>

    <section className="settings-section">
      <h3><Link2 size={17} />{copy.sync}</h3>
      <div className="shop-link-panel">
        <strong>{copy.link}</strong>
        <div className="shop-link-row">
          <input value={shopCode} onChange={(event) => setShopCode(event.target.value)} placeholder={copy.code} />
          <button className="button primary" onClick={saveLinkCode}><Link2 size={15} />{copy.connect}</button>
        </div>
        <p className="shop-link-status"><i />{copy.offline}</p>
        <small>{copy.lastSync}: {lastLinkAttempt ? new Date(lastLinkAttempt).toLocaleString(language === 'ar' ? 'ar-EG' : 'en-GB') : copy.noAttempt}</small>
        <p className="settings-note">{linkMessage || copy.localOnly}</p>
      </div>
    </section>

    <section className="settings-section">
      <h3><SlidersHorizontal size={17} />{copy.display}</h3>
      <div className="setting-row"><div><Languages size={18} /><span><strong>{t.language}</strong><small>{language === 'ar' ? t.arabic : t.english}</small></span></div>
        <div className="segmented-control"><button className={language === 'ar' ? 'selected' : ''} onClick={() => setLocale('ar')}>{t.arabic}</button>
          <button className={language === 'en' ? 'selected' : ''} onClick={() => setLocale('en')}>{t.english}</button></div></div>
      <PreferenceToggle icon={<Bell size={17} />} label={copy.notifications} checked={preferences.notifications} onChange={(value) => setPreference('notifications', value)} />
      <PreferenceToggle icon={<Vibrate size={17} />} label={copy.vibrate} checked={preferences.vibrateOnSave} onChange={(value) => setPreference('vibrateOnSave', value)} />
      <PreferenceToggle icon={<Moon size={17} />} label={copy.dark} checked={preferences.darkMode} onChange={(value) => setPreference('darkMode', value)} />
      <PreferenceToggle icon={<Volume2 size={17} />} label={copy.sound} checked={preferences.sound} onChange={(value) => setPreference('sound', value)} />
      <label className="settings-select-row"><span><SlidersHorizontal size={17} />{copy.font}</span>
        <select value={preferences.fontSize} onChange={(event) => setPreference('fontSize', event.target.value)}>
          <option value="small">{copy.small}</option><option value="normal">{copy.normal}</option><option value="large">{copy.large}</option>
        </select>
      </label>
      <label className="settings-select-row"><span><Smartphone size={17} />{copy.orientation}</span>
        <select value={preferences.orientation} onChange={(event) => setPreference('orientation', event.target.value)}>
          <option value="auto">{copy.auto}</option><option value="portrait">{copy.portrait}</option><option value="landscape">{copy.landscape}</option>
        </select>
      </label>
    </section>

    <section className="settings-section">
      <h3><Building2 size={17} />{copy.config}</h3>
      <p className="settings-note">{copy.readOnly}</p>
      {configState === 'missing' && <p className="settings-note">{copy.configUnavailable}</p>}
      {configState !== 'missing' && configState !== 'loading' && visibleConfig.length === 0 &&
        <p className="settings-note">{copy.configEmpty}</p>}
      {visibleConfig.map((row) => {
        const settings = row.settings ?? {}
        const rates = (settings.booking_rates ?? {}) as Record<string, unknown>
        const receipt = (settings.receipt ?? {}) as Record<string, unknown>
        const staff = Array.isArray(settings.users) ? settings.users as Record<string, unknown>[] : []
        const branchName = branches.find((branch) => branch.id === row.branch_id)?.name ?? row.branch_id.slice(0, 8)
        const price = (value: unknown) => `${Number(value ?? 0).toLocaleString(language === 'ar' ? 'ar-EG' : 'en-US')} EGP`
        return <div key={row.branch_id} className="config-block">
          <div className="setting-row"><div><Building2 size={17} /><span><strong>{branchName}</strong>
            <small>{copy.updated}: {row.updated_at ? formatDate(row.updated_at, language) : '—'}</small></span></div></div>
          <div className="setting-row"><div><span><strong>{copy.place}</strong><small>{String(receipt.business_name ?? '—')}</small></span></div></div>
          <div className="setting-row"><div><span><strong>{copy.phone}</strong><small dir="ltr">{String(receipt.phone ?? '—')}</small></span></div></div>
          <div className="setting-row"><div><span><strong>{copy.priceMulti}</strong><small>{price(rates.multi)}</small></span></div></div>
          <div className="setting-row"><div><span><strong>{copy.priceVisit}</strong><small>{price(rates.per_visit)}</small></span></div></div>
          <div className="setting-row"><div><span><strong>{copy.priceSingle}</strong><small>{price(rates.individual)}</small></span></div></div>
          <div className="setting-row"><div><span><strong>{copy.staff}</strong>
            <small>{staff.length ? `${staff.length}` : copy.staffEmpty}</small></span></div></div>
          {staff.filter((member) => !member.is_deleted).map((member) => (
            <div className="setting-row" key={String(member.id ?? member.username)}>
              <div><span><strong>{String(member.display_name ?? member.username ?? '—')}</strong>
                <small>{String(member.role ?? '')} · {member.is_active === false ? copy.inactive : copy.active} · {
                  Array.isArray(member.permissions) && member.permissions.length
                    ? `${member.permissions.length} ${copy.perms}` : copy.allPerms}</small></span></div>
            </div>
          ))}
        </div>
      })}
    </section>

    <section className="settings-section">
      <h3><Gamepad2 size={17} />{copy.about}</h3>
      <div className="about-version"><span>WE Gaming</span><strong>{copy.version} 2.5.3 beta</strong></div>
      <p className="settings-note">{copy.developer}</p>
    </section>
  </section>
}

function PreferenceToggle({
  icon, label, checked, onChange,
}: {
  icon: ReactNode
  label: string
  checked: boolean
  onChange: (value: boolean) => void
}) {
  return <label className="settings-toggle-row"><span>{icon}{label}</span>
    <input type="checkbox" checked={checked} onChange={(event) => onChange(event.target.checked)} />
  </label>
}

function ProfilePage({ t, user, onSignOut }: { t: Copy; user: Identity; onSignOut: () => void }) {
  return <section className="profile-page"><div className="profile-hero"><span className="profile-avatar large">{(user.email ?? 'WG').slice(0, 1).toUpperCase()}</span>
    <div><p className="eyebrow">{t.profileTitle}</p><h2>{user.email}</h2></div></div>
    <div className="panel profile-details"><div className="profile-detail-row"><span>{t.signedInAs}</span><strong>{user.email}</strong></div>
      <div className="profile-detail-row"><span>{t.userId}</span><code>{user.id}</code></div></div>
    <button className="button danger-button" onClick={onSignOut}><LogOut size={17} />{t.signOut}</button>
  </section>
}

function EmptyState({ icon, text }: { icon: ReactNode; text: string }) {
  return <div className="empty-state"><span className="empty-icon">{icon}</span><p>{text}</p></div>
}

function StatusBadge({ t, status }: { t: Copy; status: GameSession['status'] }) {
  const label = status === 'running' ? t.inUse : status === 'paused' ? t.paused : status === 'ended' ? t.inactive : t.inactive
  return <span className={`status-badge ${status}`}><i />{label}</span>
}

export default App
