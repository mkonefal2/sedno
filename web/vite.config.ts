import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { VitePWA } from 'vite-plugin-pwa';

export default defineConfig({
  base: './',
  plugins: [
    react(),
    VitePWA({
      registerType: 'autoUpdate',
      includeAssets: ['favicon.svg'],
      manifest: {
        name: 'Sedno',
        short_name: 'Sedno',
        description: 'Sedno — 10 faktów rano. Bez scrollowania.',
        lang: 'pl',
        theme_color: '#F7F5F0',
        background_color: '#F7F5F0',
        display: 'standalone',
        orientation: 'portrait',
        start_url: './',
        scope: './',
        icons: [
          {
            src: 'favicon.svg',
            sizes: 'any',
            type: 'image/svg+xml',
            purpose: 'any maskable',
          },
        ],
      },
      workbox: {
        globPatterns: ['**/*.{js,css,html,woff2}'],
        cleanupOutdatedCaches: true,
        runtimeCaching: [
          {
            urlPattern: /data\/latest\.json(\?.*)?$/i,
            handler: 'NetworkFirst',
            options: {
              cacheName: 'sedno-daily-edition',
              networkTimeoutSeconds: 5,
              expiration: {
                maxEntries: 3,
                maxAgeSeconds: 60 * 60 * 24 * 3,
              },
              cacheableResponse: {
                statuses: [0, 200],
              },
            },
          },
        ],
      },
    }),
  ],
});
