import { defineConfig, devices } from "@playwright/test";

/**
 * Panel için uçtan uca testler. Çalışan bir panel ister (docker compose up) ve yalnızca geliştirme/test
 * ortamında çalıştırılmalıdır: kampanya testi gerçekten gönderim başlatır (WhatsApp sahte moddaysa).
 *
 *   $env:E2E_EMAIL="..."; $env:E2E_PASSWORD="..."; npm run e2e
 *
 * Varsayılan olarak bilgisayardaki Chrome kullanılır; CI'da E2E_BROWSER_CHANNEL boş bırakılıp
 * `npx playwright install chromium` ile Playwright'ın kendi tarayıcısı kurulabilir.
 */
const channel = process.env.E2E_BROWSER_CHANNEL ?? "chrome";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? "github" : "list",
  timeout: 60_000,
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000",
    locale: "tr-TR",
    timezoneId: "Europe/Istanbul",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "panel", use: { ...devices["Desktop Chrome"], ...(channel ? { channel } : {}) } }],
});
