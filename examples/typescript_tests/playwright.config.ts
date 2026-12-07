import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: '.',
  testMatch: '*.spec.ts',
  use: { baseURL: 'http://localhost:3000' },
  webServer: { command: 'node server.mjs', url: 'http://localhost:3000' },
});
