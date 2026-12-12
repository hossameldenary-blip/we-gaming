import type { CapacitorConfig } from '@capacitor/cli'

// عنوان نسخة الويب اللي الـ APK بيحمّلها مباشرة.
// أي نشر جديد على نفس الرابط بيظهر في التطبيق بدون إعادة تسطيب.
// الـ service worker بيحفظ قشرة التطبيق عشان يفتح أوفلاين بعد أول تشغيل.
const LIVE_WEB_URL = 'https://we-play.we-gaming.workers.dev'

const config: CapacitorConfig = {
  appId: 'com.wegaming.mobile',
  appName: 'WE Gaming',
  webDir: 'dist',
  server: {
    androidScheme: 'https',
    url: LIVE_WEB_URL,
    allowNavigation: ['we-play.we-gaming.workers.dev'],
  },
}

export default config
