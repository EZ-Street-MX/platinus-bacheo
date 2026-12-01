const path = require('node:path');
const {defineConfig} = require('@playwright/test');

const entorno = Object.fromEntries(
  Object.entries(process.env).filter(([k]) => k !== 'PLATINUS_PASSWORD')
);
module.exports = defineConfig({
  testDir: '.',
  workers: 1,
  timeout: 40000,
  use: {
    baseURL: 'http://127.0.0.1:8328',
    browserName: 'chromium',
    launchOptions: process.env.PLATINUS_CHROMIUM ? {executablePath: process.env.PLATINUS_CHROMIUM} : {},
    acceptDownloads: true,
    trace: 'off',
  },
  webServer: {
    command: 'python -m tests.e2e.servidor',
    cwd: path.resolve(__dirname, '../..'),
    env: entorno,
    url: 'http://127.0.0.1:8328/api/health',
    timeout: 30000,
    reuseExistingServer: false,
  },
});
