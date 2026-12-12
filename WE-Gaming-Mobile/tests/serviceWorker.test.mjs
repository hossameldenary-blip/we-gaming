import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import test from 'node:test'

const sw = readFileSync(resolve(process.cwd(), 'public/sw.js'), 'utf8')

test('service worker activates updates immediately and claims open pages', () => {
  assert.match(sw, /self\.skipWaiting\(\)/)
  assert.match(sw, /self\.clients\.claim\(\)/)
  assert.match(sw, /self\.addEventListener\('message'/)
})

test('service worker clears only old app caches on every new build', () => {
  assert.match(sw, /const CACHE_PREFIX = 'we-gaming-mobile-'/)
  assert.match(sw, /const CACHE_NAME = `\$\{CACHE_PREFIX\}\$\{BUILD_VERSION\}`/)
  assert.match(sw, /key\.startsWith\(CACHE_PREFIX\) && key !== CACHE_NAME/)
  assert.match(sw, /caches\.delete\(key\)/)
  // ممنوع يمسح تخزين التطبيق نفسه (IndexedDB/localStorage).
  assert.doesNotMatch(sw, /indexedDB\.deleteDatabase|localStorage\.clear/)
})

test('index.html is network-first while static assets are cache-first', () => {
  const navigationBranch = sw.slice(
    sw.indexOf("request.mode === 'navigate'"),
    sw.indexOf('// الملفات الثابتة'),
  )
  assert.match(navigationBranch, /fetch\(request, \{ cache: 'no-store' \}\)/)
  assert.match(navigationBranch, /caches\.match\(INDEX_URL\)/)

  const assetBranch = sw.slice(sw.indexOf('if (isStaticAsset'), sw.indexOf('// أي GET تاني'))
  assert.ok(assetBranch.indexOf('caches.match(request)') < assetBranch.indexOf('await fetch(request)'))
})

test('service worker version placeholder is replaced at build time', () => {
  assert.match(sw, /__BUILD_VERSION__/)
})
