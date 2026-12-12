/* eslint-disable no-restricted-globals */
// نسخة الكاش بتتغيّر مع كل build من خلال vite.config.ts.
// لو الملف اتقدّم بدون build (مثلًا في وضع التطوير) بنستخدم نسخة آمنة.
const BUILD_VERSION = '__BUILD_VERSION__'
const CACHE_PREFIX = 'we-gaming-mobile-'
const CACHE_NAME = `${CACHE_PREFIX}${BUILD_VERSION}`
const SCOPE_URL = self.registration.scope
const INDEX_URL = new URL('index.html', SCOPE_URL).href
const APP_SHELL = [
  SCOPE_URL,
  INDEX_URL,
  new URL('manifest.webmanifest', SCOPE_URL).href,
  new URL('logo.svg', SCOPE_URL).href,
]

self.addEventListener('install', (event) => {
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE_NAME)
    // كل عنصر بيتحمّل من الشبكة ويُحفظ لوحده؛ فشل صورة أو أيقونة
    // ما يمنعش تثبيت النسخة الجديدة من الـ service worker.
    await Promise.allSettled(
      APP_SHELL.map((url) => cache.add(new Request(url, { cache: 'reload' }))),
    )
    // التحديث بيتفعّل فورًا بدون ما نستنى المستخدم يقفل كل الصفحات.
    await self.skipWaiting()
  })())
})

self.addEventListener('activate', (event) => {
  event.waitUntil((async () => {
    // بنمسح كاش الإصدارات القديمة بس. بيانات التطبيق (IndexedDB/localStorage)
    // ما بتتمسحش هنا نهائيًا.
    const keys = await caches.keys()
    await Promise.all(
      keys
        .filter((key) => key.startsWith(CACHE_PREFIX) && key !== CACHE_NAME)
        .map((key) => caches.delete(key)),
    )
    // خلّي النسخة الجديدة تتحكم في الصفحات المفتوحة فورًا بعد التثبيت.
    await self.clients.claim()
  })())
})

self.addEventListener('message', (event) => {
  if (event.data === 'SKIP_WAITING') void self.skipWaiting()
})

function isStaticAsset(request, url) {
  if (request.destination && ['script', 'style', 'image', 'font', 'manifest'].includes(request.destination)) {
    return true
  }
  return /\.(?:js|mjs|css|svg|png|jpe?g|webp|gif|ico|woff2?|ttf|otf|webmanifest|json)$/i.test(url.pathname)
}

async function refreshAsset(request) {
  try {
    const response = await fetch(request, { cache: 'no-cache' })
    if (response.ok && response.type === 'basic') {
      const cache = await caches.open(CACHE_NAME)
      await cache.put(request, response.clone())
    }
  } catch {
    // مفيش اتصال؛ الكاش القديم شغال.
  }
}

self.addEventListener('fetch', (event) => {
  const request = event.request
  const url = new URL(request.url)
  if (request.method !== 'GET' || url.origin !== self.location.origin) return

  if (request.mode === 'navigate') {
    // index.html من الشبكة الأول دايمًا مع تخطي كاش المتصفح،
    // وبعدين الكاش كخطة بديلة لما النت يقطع.
    event.respondWith((async () => {
      try {
        const response = await fetch(request, { cache: 'no-store' })
        if (response.ok) {
          const cache = await caches.open(CACHE_NAME)
          await cache.put(INDEX_URL, response.clone())
        }
        return response
      } catch {
        return (await caches.match(INDEX_URL))
          || (await caches.match(SCOPE_URL))
          || Response.error()
      }
    })())
    return
  }

  // الملفات الثابتة (JS/CSS/صور/خطوط) من الكاش فورًا،
  // وفي نفس الوقت بنجددها في الخلفية لو النت متاح.
  if (isStaticAsset(request, url)) {
    event.respondWith((async () => {
      const cached = await caches.match(request)
      if (cached) {
        event.waitUntil(refreshAsset(request))
        return cached
      }
      try {
        const response = await fetch(request)
        if (response.ok && response.type === 'basic') {
          const cache = await caches.open(CACHE_NAME)
          await cache.put(request, response.clone())
        }
        return response
      } catch {
        return Response.error()
      }
    })())
    return
  }

  // أي GET تاني (زي manifest أو ملفات مش مصنّفة): من الشبكة مع fallback للكاش.
  event.respondWith((async () => {
    try {
      const response = await fetch(request)
      if (response.ok && response.type === 'basic') {
        const cache = await caches.open(CACHE_NAME)
        await cache.put(request, response.clone())
      }
      return response
    } catch {
      return (await caches.match(request)) || Response.error()
    }
  })())
})
