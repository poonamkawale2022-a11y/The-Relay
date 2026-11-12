import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Point the dev proxy at the backend you are actually running. The normal
// Groq backend uses 8000; the stand-in backend can use 8001. Override with
// VITE_API_TARGET, for example: VITE_API_TARGET=http://127.0.0.1:8001 npm run dev
const apiTarget = process.env.VITE_API_TARGET ?? 'http://127.0.0.1:8000';

const proxy = {
  target: apiTarget,
  changeOrigin: true,
};

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        ...proxy,
        rewrite: (path) => path.replace(/^\/api/, ''),
      },
      '/health': proxy,
      '/retrieve': proxy,
      '/ask': proxy,
    },
  },
});
