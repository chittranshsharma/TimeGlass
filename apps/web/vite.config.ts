import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

export default defineConfig(({ mode }) => ({
  plugins: [react(), tailwindcss()],
  server: { proxy: { '/api': 'http://127.0.0.1:8765', '/health': 'http://127.0.0.1:8765', '/ready': 'http://127.0.0.1:8765' } },
  // The demo is the same dashboard reading recorded files. Relative paths let it live in any folder.
  ...(mode === 'demo'
    ? { base: './', publicDir: 'public-demo', build: { outDir: 'dist-demo', emptyOutDir: true } }
    : { build: { outDir: '../../src/timeglass/web', emptyOutDir: true } }),
}));
