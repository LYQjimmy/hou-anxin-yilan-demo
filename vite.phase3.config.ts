// Local Phase 3 only. The existing deployment configuration stays unchanged.
import tailwindcss from '@tailwindcss/postcss';
import vinext from 'vinext';
import { defineConfig } from 'vite';

export default defineConfig({
  plugins: [vinext()],
  css: { postcss: { plugins: [tailwindcss()] } },
  server: {
    host: '127.0.0.1',
    port: 4300,
    strictPort: true,
    allowedHosts: ['127.0.0.1'],
  },
});
