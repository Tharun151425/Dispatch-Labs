import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

const api = process.env.DISPATCH_API ?? 'http://127.0.0.1:8000';

export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy: { '/api': { target: api, changeOrigin: true } } },
  preview: { port: 4173, proxy: { '/api': { target: api, changeOrigin: true } } },
  build: { chunkSizeWarningLimit: 900 },
});
