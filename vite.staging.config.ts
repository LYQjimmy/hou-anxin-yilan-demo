import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/postcss';
import { fileURLToPath } from 'node:url';

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '');
  const api = env.HOUANXIN_PUBLIC_API_BASE || '/api';
  // Staging cookies and CSP intentionally require same origin.
  if (api !== '/api') throw new Error('Staging requires the same-origin /api endpoint');
  return {
    root: 'staging',
    publicDir: false,
    plugins: [react()],
    resolve: { alias: { '@': fileURLToPath(new URL('.', import.meta.url)) } },
    define: { __HOUANXIN_API_BASE__: JSON.stringify(api) },
    css: { postcss: { plugins: [tailwindcss()] } },
    build: { outDir: '../dist-staging', emptyOutDir: true, sourcemap: false },
  };
});
