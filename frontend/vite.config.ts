import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '');
  // In development the dashboard talks to the API through this same origin so
  // the session cookie stays first-party, exactly like the production rewrite.
  const apiTarget = env.VITE_API_URL || 'http://localhost:8000';

  return {
    plugins: [react()],
    server: {
      proxy: {
        '/api': {
          target: apiTarget,
          changeOrigin: true,
        },
      },
    },
    build: {
      rollupOptions: {
        output: {
          manualChunks(id) {
            if (!id.includes('node_modules')) return;
            if (
              id.includes('recharts') ||
              id.includes('d3-') ||
              id.includes('internmap') ||
              id.includes('decimal.js')
            ) {
              return 'charts';
            }
            if (id.includes('lucide-react')) return 'icons';
            if (id.includes('react')) return 'react';
            return 'vendor';
          },
        },
      },
    },
  };
});
