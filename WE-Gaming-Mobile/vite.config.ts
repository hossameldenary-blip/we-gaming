import { existsSync, readFileSync, writeFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { defineConfig, type Plugin } from 'vite'
import react from '@vitejs/plugin-react'

const projectRoot = process.cwd()
const packageJson = JSON.parse(
  readFileSync(resolve(projectRoot, 'package.json'), 'utf8'),
) as { version?: string }
const appVersion = packageJson.version ?? '0.0.0'
// مع كل build بنولّد هوية جديدة: تغيير اسم كاش الـ service worker
// معناه أن النسخة الجديدة تمسح كاش الإصدار القديم تلقائيًا.
const buildId = `${appVersion}-${Date.now().toString(36)}`

function injectBuildVersion(): Plugin {
  return {
    name: 'we-gaming-build-version',
    apply: 'build',
    // closeBundle بيشتغل بعد ما Vite ينسخ مجلد public لـ dist.
    closeBundle() {
      const serviceWorkerPath = resolve(projectRoot, 'dist/sw.js')
      if (existsSync(serviceWorkerPath)) {
        const source = readFileSync(serviceWorkerPath, 'utf8')
        writeFileSync(serviceWorkerPath, source.replaceAll('__BUILD_VERSION__', buildId))
      }
      writeFileSync(
        resolve(projectRoot, 'dist/version.json'),
        JSON.stringify({ version: appVersion, build: buildId }, null, 2),
      )
    },
  }
}

export default defineConfig({
  base: './',
  plugins: [react(), injectBuildVersion()],
  build: {
    rolldownOptions: {
      output: {
        // أسماء الملفات بحروف صغيرة فقط: بعض الاستضافات (Netlify) بتتعامل
        // مع المسارات بحساسية لحالة الأحرف، والـ hash الافتراضي فيه حروف كبيرة.
        hashCharacters: 'hex',
      },
    },
  },
  define: {
    __APP_VERSION__: JSON.stringify(appVersion),
    __BUILD_ID__: JSON.stringify(buildId),
  },
  server: {
    host: true,
  },
})
