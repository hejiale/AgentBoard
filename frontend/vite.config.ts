import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, '.', '');
  const backend = env.AGENTBOARD_BACKEND_URL || 'http://127.0.0.1:8787';

  return {
    plugins: [react()],
    define: {
      // Rendered in the sidebar so a stale dist is obvious at a glance.
      __AGENTBOARD_BUILD_TIME__: JSON.stringify(new Date().toISOString()),
    },
    server: {
      host: '127.0.0.1',
      port: 5199,
      strictPort: true,
      proxy: {
        '/api': {
          target: backend,
          changeOrigin: false,
        },
      },
    },
    build: {
      outDir: 'dist',
      sourcemap: false,
    },
  };
});