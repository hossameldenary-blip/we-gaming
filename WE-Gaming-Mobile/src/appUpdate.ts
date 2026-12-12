import { BUILD_ID } from './version'

const RELOAD_GUARD_KEY = 'we-gaming.mobile.sw-last-reload'
const RELOAD_GUARD_MS = 15_000
const UPDATE_CHECK_MS = 30 * 60_000

let registration: ServiceWorkerRegistration | null = null

function reloadOnceForUpdate(): void {
  try {
    const lastReload = Number(sessionStorage.getItem(RELOAD_GUARD_KEY) ?? 0)
    // حماية بسيطة: لو الصفحة اتعملها reload قريب جدًا من نفس التحديث ما نكررهاش.
    if (Number.isFinite(lastReload) && Date.now() - lastReload < RELOAD_GUARD_MS) return
    sessionStorage.setItem(RELOAD_GUARD_KEY, String(Date.now()))
  } catch {
    // sessionStorage ممكن يكون مقفول؛ الـ reload نفسه مش هيتأثر.
  }
  window.location.reload()
}

function activateWhenReady(worker: ServiceWorker | null): void {
  if (!worker) return
  worker.addEventListener('statechange', () => {
    // لو في نسخة جديدة اتثبتت والصفحة الحالية متحكم فيها بنسخة قديمة،
    // نطلب منها تتفعّل فورًا. clients.claim هيوصّل التغيير للصفحة.
    if (worker.state === 'installed' && navigator.serviceWorker.controller) {
      worker.postMessage('SKIP_WAITING')
    }
  })
}

async function registerServiceWorker(): Promise<void> {
  try {
    const nextRegistration = await navigator.serviceWorker.register(
      `${import.meta.env.BASE_URL}sw.js`,
      { updateViaCache: 'none' },
    )
    registration = nextRegistration

    if (nextRegistration.waiting) nextRegistration.waiting.postMessage('SKIP_WAITING')
    activateWhenReady(nextRegistration.installing)
    nextRegistration.addEventListener('updatefound', () => {
      activateWhenReady(nextRegistration.installing)
    })

    // فحص فوري عند فتح التطبيق، وبعدها فحص هادي كل نص ساعة.
    await nextRegistration.update().catch(() => undefined)
    window.setInterval(() => {
      if (document.visibilityState === 'visible') void checkForAppUpdate()
    }, UPDATE_CHECK_MS)
  } catch (error) {
    console.error('[app-update] service worker registration failed', error)
  }
}

/** يستخدمه زرار المزامنة/التحديث عشان يبص على نسخة ويب جديدة في نفس الوقت. */
export async function checkForAppUpdate(): Promise<void> {
  try {
    await registration?.update()
  } catch {
    // التحديث اختياري؛ المزامنة نفسها لازم تكمّل.
  }
}

export function registerAppUpdates(): void {
  if (!('serviceWorker' in navigator)) return

  // بنسجّل listener قبل التثبيت عشان نعرف إذا كانت الصفحة متحكم فيها
  // من الأول (تحديث) أو دي أول مرة (تثبيت) — أول مرة ما نعملش reload.
  const hadController = Boolean(navigator.serviceWorker.controller)
  navigator.serviceWorker.addEventListener('controllerchange', () => {
    if (!hadController) return
    // النسخة الجديدة مسكت الصفحة: reload مرة واحدة بس عشان نشغّل الكود الجديد.
    reloadOnceForUpdate()
  })

  if (document.readyState === 'complete') void registerServiceWorker()
  else window.addEventListener('load', () => void registerServiceWorker(), { once: true })

  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') void checkForAppUpdate()
  })
}

// بنصدّرها عشان تظهر في شاشة الإعدادات لو حبينا نعرض build id.
export const APP_BUILD_ID = BUILD_ID
