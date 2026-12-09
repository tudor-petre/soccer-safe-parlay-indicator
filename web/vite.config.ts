import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  base: './', // served under /soccer-safe-parlay-indicator/ on GitHub Pages
  publicDir: '../site', // site/data (written by `python -m sspi.refresh`) -> dist/data
})
