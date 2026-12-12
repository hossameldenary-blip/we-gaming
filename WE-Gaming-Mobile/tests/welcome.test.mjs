import assert from 'node:assert/strict'
import test from 'node:test'
import {
  detectLanguage, isReturningVisit, markWelcomeSeen, resolveWelcome, welcomeText,
} from '../src/welcome.ts'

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

const storage = new MemoryStorage()
Object.defineProperty(globalThis, 'localStorage', { value: storage, configurable: true })
Object.defineProperty(globalThis, 'document', {
  value: { documentElement: { lang: 'ar' } },
  configurable: true,
})

test('first visit says Welcome / مرحبا', () => {
  storage.clear()
  assert.equal(welcomeText('en', false), 'Welcome')
  assert.equal(welcomeText('ar', false), 'مرحبا')
})

test('later visits say Welcome back / مرحبا بك مرة أخرى', () => {
  assert.equal(welcomeText('en', true), 'Welcome back')
  assert.equal(welcomeText('ar', true), 'مرحبا بك مرة أخرى')
})

test('the first-visit flag is saved between opens', () => {
  storage.clear()
  assert.equal(isReturningVisit(), false)

  markWelcomeSeen()
  assert.equal(isReturningVisit(), true)
})

test('text follows the saved interface language', () => {
  storage.clear()
  storage.setItem('wg-language', 'en')
  assert.equal(detectLanguage(), 'en')
  assert.deepEqual(resolveWelcome(), { language: 'en', returning: false, text: 'Welcome' })

  storage.setItem('wg-language', 'ar')
  markWelcomeSeen()
  assert.deepEqual(resolveWelcome(), { language: 'ar', returning: true, text: 'مرحبا بك مرة أخرى' })
})
