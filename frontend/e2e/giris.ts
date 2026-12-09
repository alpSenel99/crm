import { expect, type Page } from "@playwright/test";

/**
 * Panele giriş yapar. Yenileme anahtarı her kullanımda değiştiği için oturum testler arasında paylaşılmaz;
 * her test kendi girişini yapar. Bilgiler ortam değişkeninden gelir, koda yazılmaz.
 */
export function credentials() {
  const email = process.env.E2E_EMAIL;
  const password = process.env.E2E_PASSWORD;
  if (!email || !password) throw new Error("E2E_EMAIL ve E2E_PASSWORD ortam değişkenlerini tanımlayın.");
  return { email, password };
}

export async function login(page: Page, next = "/") {
  const { email, password } = credentials();
  await page.goto("/giris");
  await page.getByLabel("E-posta").fill(email);
  await page.getByLabel("Parola").fill(password);
  await page.getByRole("button", { name: "Giriş yap" }).click();
  await expect(page.getByRole("navigation", { name: "Ana menü" })).toBeVisible();
  if (next !== "/") await page.goto(next);
}
