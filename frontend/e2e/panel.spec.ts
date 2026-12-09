import { expect, test } from "@playwright/test";
import { credentials, login } from "./giris";

const stamp = () => new Date().toISOString().slice(0, 16).replace("T", " ");

test("korunan sayfalar oturumsuz açılmaz, yanlış parola reddedilir", async ({ page }) => {
  await page.goto("/uyeler");
  await expect(page).toHaveURL(/\/giris/);
  await page.getByLabel("E-posta").fill(credentials().email);
  await page.getByLabel("Parola").fill("yanlis-parola-" + Date.now());
  await page.getByRole("button", { name: "Giriş yap" }).click();
  await expect(page.getByRole("alert").filter({ hasText: /./ })).toBeVisible();
  await expect(page).toHaveURL(/\/giris/);
});

test("sistem sağlığı ve bildirimler açılır", async ({ page }) => {
  await login(page, "/sistem-sagligi");
  await expect(page.getByRole("heading", { name: "Sistem sağlığı" })).toBeVisible();
  await expect(page.getByText("İş kuyruğu")).toBeVisible();
  await page.getByRole("link", { name: /Bildirimler/ }).click();
  await expect(page.getByRole("heading", { name: "Bildirimler" })).toBeVisible();
});

test("akış oluşturulur, yayınlanır ve silinir", async ({ page }) => {
  const name = `E2E akış ${stamp()}`;
  await login(page, "/akislar");
  await page.getByRole("button", { name: /Yeni akış/ }).click();
  await page.getByRole("radio", { name: /Toplantı katılım teyidi/ }).click();
  await page.getByLabel("Akış adı").fill(name);
  await page.getByLabel("Hangi mesajla başlasın?").fill(`e2e${Date.now()}`);
  await page.getByRole("button", { name: "Oluştur" }).click();

  await expect(page).toHaveURL(/\/akislar\/[0-9a-f-]{36}/);
  await expect(page.getByText("Yayınlanmadı")).toBeVisible();
  await page.getByRole("button", { name: "Yayınla" }).click();
  await expect(page.getByText(/Sürüm 1 yayınlandı/)).toBeVisible();
  await expect(page.getByText("Yayında: sürüm 1")).toBeVisible();

  await page.getByRole("button", { name: "Akışı sil" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Akışı sil" }).click();
  await expect(page).toHaveURL(/\/akislar$/);
  await expect(page.getByText(name)).toHaveCount(0);
});

test("kampanya taslağı kaydedilir ve gönderim başlar", async ({ page }) => {
  // Gerçek üyelere mesaj gitmesin: yalnızca WhatsApp test (sahte) modundayken çalışır
  const status = page.waitForResponse((r) => r.url().includes("/api/v1/system/whatsapp-status") && r.ok());
  await login(page);
  await page.goto("/whatsapp-baglantisi");
  const { mode } = (await (await status).json()) as { mode: string };
  test.skip(mode !== "mock", "WhatsApp gerçek modda; kampanya testi atlandı.");

  const name = `E2E kampanya ${stamp()}`;
  await page.goto("/kampanyalar/yeni");
  await page.getByLabel("Kampanya adı").fill(name);
  await page.getByLabel("Onaylı şablon").selectOption({ label: "toplanti_sonrasi_tesekkur" });
  for (const input of await page.locator('input[id^="c-v-"]').all()) {
    if (!(await input.inputValue())) await input.fill("E2E deneme");
  }
  await page.getByRole("button", { name: "Taslağı kaydet" }).click();

  await expect(page).toHaveURL(/\/kampanyalar\/[0-9a-f-]{36}$/);
  await expect(page.getByRole("heading", { name })).toBeVisible();
  const start = page.getByRole("button", { name: "Gönderimi başlat" });
  await expect(start).toBeEnabled();
  await start.click();
  await page.getByRole("dialog").getByRole("button", { name: /üyeye gönder/ }).click();
  await expect(page.getByText(/Gönderiliyor|Tamamlandı/).first()).toBeVisible({ timeout: 30_000 });
});
