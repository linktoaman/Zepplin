import { defineConfig, devices } from '@playwright/test';
import { backendURL, cutoverURL, frontendURL, initialPassword } from './support/settings';

export default defineConfig({
  testDir: './tests',
  workers: 1,
  fullyParallel: false,
  retries: 0,
  use: {
    baseURL: frontendURL,
    headless: true,
    trace: 'on',
    screenshot: 'on',
    video: 'on',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: [
    {
      command: 'bash e2e/support/start-backend.sh',
      cwd: '..',
      env: {
        AUTH_ORIGIN: frontendURL,
        AUTH_SIGN_IN_IDENTIFIER_LIMIT: '100',
        AUTH_SIGN_IN_SOURCE_LIMIT: '100',
        E2E_BACKEND_PORT: new URL(backendURL).port,
        E2E_INITIAL_PASSWORD: initialPassword,
      },
      url: `${backendURL}/api/health`,
      reuseExistingServer: false,
      timeout: 180000,
    },
    {
      command: `([ -x node_modules/.bin/vite ] || npm ci) && npm run dev -- --host 127.0.0.1 --port ${new URL(frontendURL).port}`,
      cwd: '../frontend',
      env: { API_PROXY_TARGET: backendURL },
      url: frontendURL,
      reuseExistingServer: false,
      timeout: 180000,
    },
    {
      command: 'bash e2e/support/start-backend.sh cutover',
      cwd: '..',
      env: {
        AUTH_ORIGIN: cutoverURL,
        AUTH_SIGN_IN_IDENTIFIER_LIMIT: '100',
        AUTH_SIGN_IN_SOURCE_LIMIT: '100',
        E2E_BACKEND_PORT: new URL(cutoverURL).port,
      },
      url: `${cutoverURL}/api/health`,
      reuseExistingServer: false,
      timeout: 180000,
      gracefulShutdown: { signal: 'SIGTERM', timeout: 10000 },
    },
  ],
});
