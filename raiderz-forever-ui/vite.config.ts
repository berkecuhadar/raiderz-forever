import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Served from the root of a custom domain. For a project page on
// github.io/<repo>/, set VITE_BASE=/<repo>/ at build time.
export default defineConfig({
  plugins: [react()],
  base: process.env.VITE_BASE || '/',
});
