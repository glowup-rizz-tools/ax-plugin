// 화면 빌드 설정: web/ 을 dist/ 로 만든다. dist/ 는 서버(server/http/staticFiles.ts)가 내보낸다.
import path from 'node:path';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

export default defineConfig({
  root: 'web',
  envDir: '..',
  plugins: [react()],
  resolve: { alias: { '@': path.resolve(import.meta.dirname, 'web') } },
  build: { outDir: '../dist', emptyOutDir: true },
});
