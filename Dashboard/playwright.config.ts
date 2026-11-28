import { defineConfig } from '@playwright/test';
const port = Number(process.env.VIETPULSE_TEST_PORT || 3100);
if (!Number.isInteger(port) || port < 1024 || port > 65535) throw new Error('Invalid VIETPULSE_TEST_PORT');
export default defineConfig({
  testDir: './tests/browser', timeout: 120000, workers: 1,
  use: { baseURL: `http://127.0.0.1:${port}`, channel: 'msedge', headless: true },
  webServer: { command: `node server.ts --port ${port}`, url: `http://127.0.0.1:${port}/api/market/health`,
    reuseExistingServer: false, timeout: 120000, env: { NODE_ENV: 'production', VIETPULSE_NEWS_AUTOCOLLECT: 'false', VIETPULSE_CLOUD_AUTOSYNC: 'false' } },
});
