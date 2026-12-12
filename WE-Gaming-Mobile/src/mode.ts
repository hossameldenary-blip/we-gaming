export type AppMode = 'owner' | 'customer'

const MODE_KEY = 'wg-app-mode-v1'

export function readMode(): AppMode | null {
  try {
    const value = localStorage.getItem(MODE_KEY)
    return value === 'owner' || value === 'customer' ? value : null
  } catch {
    return null
  }
}

export function saveMode(mode: AppMode): void {
  try {
    localStorage.setItem(MODE_KEY, mode)
  } catch {
    // الوضع يفضل في الذاكرة لو التخزين مقفول.
  }
}

export function clearMode(): void {
  try {
    localStorage.removeItem(MODE_KEY)
  } catch {
    // مفيش حاجة نعملها.
  }
}
