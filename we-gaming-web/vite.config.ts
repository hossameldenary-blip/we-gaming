import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import { VitePWA } from 'vite-plugin-pwa'

export default defineConfig({
  plugins: [
    react(),
    VitePWA({
      registerType: 'autoUpdate',
      includeAssets: ['favicon.svg', 'w-gaming-icon.svg', 'w-gaming-logo.svg'],
      manifest: {
        name: 'W Gaming - إدارة مراكز الألعاب',
        short_name: 'W Gaming',
        description: 'متابعة الفروع والجلسات والمخزون',
        theme_color: '#0b0f15',
        background_color: '#0b0f15',
        display: 'standalone',
        start_url: '/',
        dir: 'rtl',
        lang: 'ar',
        icons: [
          { src: '/w-gaming-icon.svg', sizes: 'any', type: 'image/svg+xml', purpose: 'any' },
          { src: '/w-gaming-icon.svg', sizes: 'any', type: 'image/svg+xml', purpose: 'maskable' },
        ],
      },
    }),
  ],
})
