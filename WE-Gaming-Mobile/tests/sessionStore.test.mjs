import assert from 'node:assert/strict'
import test from 'node:test'
import {
  clearDraftUsername, clearStoredSession, readDraftUsername, readStoredIdentity,
  readStoredSession, writeDraftUsername, writeStoredSession,
} from '../src/sessionStore.ts'

class MemoryStorage {
  #items = new Map()

  getItem(key) {
    return this.#items.has(key) ? this.#items.get(key) : null
  }

  setItem(key, value) {
    this.#items.set(key, String(value))
  }

  removeItem(key) {
    this.#items.delete(key)
  }

  clear() {
    this.#items.clear()
  }
}

Object.defineProperty(globalThis, 'localStorage', {
  value: new MemoryStorage(),
  configurable: true,
})

const identity = {
  tenant_id: 'tenant-1',
  branch_id: 'branch-1',
  device_id: 'device-1',
  role: 'owner',
  activation_code: 'ABCD-1234',
  fingerprint: 'fingerprint-1',
}

test('persists activation identity and username for the next refresh', () => {
  writeStoredSession(identity, '  حسام  ')

  const stored = readStoredSession()
  assert.ok(stored)
  assert.equal(stored.identity.branch_id, 'branch-1')
  assert.equal(stored.identity.username, 'حسام')
  assert.equal(stored.username, 'حسام')
  assert.equal(readStoredIdentity()?.device_id, 'device-1')

  // المحاكاة: الصفحة اتعملها refresh وقرأت من localStorage من جديد.
  const afterRefresh = readStoredSession()
  assert.equal(afterRefresh?.identity.tenant_id, 'tenant-1')
  assert.equal(afterRefresh?.username, 'حسام')
})

test('keeps the username when identity is saved without an explicit name', () => {
  writeStoredSession(identity, 'اسم قديم')
  writeStoredSession(identity)

  assert.equal(readStoredSession()?.username, 'اسم قديم')
  assert.equal(readStoredIdentity()?.username, 'اسم قديم')
})

test('ignores malformed stored sessions instead of breaking startup', () => {
  localStorage.setItem('we-gaming.mobile.session.v1', '{not-json')
  assert.equal(readStoredSession(), null)

  localStorage.setItem('we-gaming.mobile.session.v1', JSON.stringify({ identity: { branch_id: 'x' } }))
  assert.equal(readStoredSession(), null)
})

test('draft username survives while typing but is cleared after activation', () => {
  writeDraftUsername('  موظف جديد  ')
  assert.equal(readDraftUsername(), 'موظف جديد')
  clearDraftUsername()
  assert.equal(readDraftUsername(), '')
})

test('clearing the session removes the identity and username', () => {
  writeStoredSession(identity, 'حسام')
  clearStoredSession()

  assert.equal(readStoredSession(), null)
  assert.equal(readStoredIdentity(), null)
})
