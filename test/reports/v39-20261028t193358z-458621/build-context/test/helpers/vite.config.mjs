import { createRequire } from 'node:module';
import { pathToFileURL, fileURLToPath } from 'node:url';
const require = createRequire(new URL('../../frontend/package.json', import.meta.url));
const { default: react } = await import(/* @vite-ignore */ pathToFileURL(require.resolve('@vitejs/plugin-react')).href);
export default {
  root: fileURLToPath(new URL('../../frontend', import.meta.url)),
  envDir: false,
  plugins: [react()],
  cacheDir: process.env.VERIFY39_VITE_CACHE,
  server: {
    host: '127.0.0.1', port: Number(process.env.VERIFY39_PORT || 18639), strictPort: true,
    // An unmatched mocked API request must never reach the normal Django service.
    proxy: {}, fs: { allow: [fileURLToPath(new URL('../..', import.meta.url))] },
  },
};
