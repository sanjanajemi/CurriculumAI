import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';

// Keeping browser requests on the frontend origin makes Django cookies and
// Retry-After readable without changing the backend's CORS response headers.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '');
  return {
    plugins: [react()],
    server: {
      // Preserve the browser's localhost Host header: the Docker-internal
      // backend hostname is a transport destination, not a trusted public host.
      proxy: { '/api': { target: env.DEV_API_TARGET || 'http://localhost:8000', changeOrigin: false } },
    },
  };
});
