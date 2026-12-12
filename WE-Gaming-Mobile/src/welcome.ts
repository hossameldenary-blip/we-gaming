const WELCOME_SEEN_KEY = 'we-gaming.mobile.welcome-seen.v1'
const LANGUAGE_KEY = 'wg-language'

export type WelcomeLanguage = 'ar' | 'en'

function storage(): Storage | null {
  try {
    if (typeof localStorage === 'undefined') return null
    return localStorage
  } catch {
    // التخزين ممكن يكون مقفول؛ بنرجع للعربي ومن غير تذكر.
    return null
  }
}

/** لغة الواجهة: من الإعداد المحفوظ، وإلا من لغة الصفحة، وإلا عربي. */
export function detectLanguage(): WelcomeLanguage {
  const saved = storage()?.getItem(LANGUAGE_KEY)
  if (saved === 'en' || saved === 'ar') return saved
  const htmlLang = typeof document !== 'undefined' ? document.documentElement.lang : ''
  return htmlLang.toLowerCase().startsWith('en') ? 'en' : 'ar'
}

/** هل الجهاز فتح التطبيق قبل كده؟ التمييز محفوظ بين الجلسات. */
export function isReturningVisit(): boolean {
  return storage()?.getItem(WELCOME_SEEN_KEY) === '1'
}

/** يتنادى بعد أول عرض للواجهة، عشان المرة الجاية تبقى «مرحبا بك مرة أخرى». */
export function markWelcomeSeen(): void {
  try {
    storage()?.setItem(WELCOME_SEEN_KEY, '1')
  } catch {
    // مش مشكلة: أسوأ حالة إن الترحيب يفضل «مرحبا».
  }
}

export type WelcomeState = {
  language: WelcomeLanguage
  returning: boolean
  text: string
}

export function welcomeText(language: WelcomeLanguage, returning: boolean): string {
  if (language === 'ar') return returning ? 'مرحبا بك مرة أخرى' : 'مرحبا'
  return returning ? 'Welcome back' : 'Welcome'
}

export function resolveWelcome(
  language: WelcomeLanguage = detectLanguage(),
  returning: boolean = isReturningVisit(),
): WelcomeState {
  return { language, returning, text: welcomeText(language, returning) }
}
