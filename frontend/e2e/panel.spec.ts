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

test("şikâyet mercie iletilir", async ({ page, request }) => {
  // Simülatör ve sahte posta kutusu yalnızca WhatsApp test (sahte) modunda çalışır
  const { email, password } = credentials();
  const login_ = await request.post("/api/v1/auth/login", { data: { email, password } });
  expect(login_.ok()).toBeTruthy();
  const headers = { Authorization: `Bearer ${((await login_.json()) as { access_token: string }).access_token}` };
  const wa = (await (await request.get("/api/v1/system/whatsapp-status", { headers })).json()) as { mode: string };
  test.skip(wa.mode !== "mock", "WhatsApp gerçek modda; şikâyet testi atlandı.");

  // Etkin bir mercii (yoksa oluşturulur)
  const authorityName = "E2E deneme merciisi";
  const authorities = (await (await request.get("/api/v1/authorities", { headers })).json()) as { name: string; is_active: boolean }[];
  if (!authorities.some((a) => a.name === authorityName && a.is_active)) {
    const created = await request.post("/api/v1/authorities", {
      headers,
      data: { name: authorityName, email: "e2e-mercii@kurum.example", categories: [] },
    });
    expect(created.ok()).toBeTruthy();
  }

  // Simülatörden kayıtlı olmayan bir numarayla şikâyet gelir; asistan (sahte yapay zekâ) kaydı açar
  const marker = `E2E${Date.now()}`;
  const phone = `90532${String(Date.now()).slice(-7)}`;
  const sim = await request.post("/api/v1/simulator/inbound", {
    headers,
    data: { phone, text: `Sokağımızdaki çöpler üç gündür alınmıyor ${marker}`, profile_name: "E2E Vatandaş" },
  });
  expect(sim.ok()).toBeTruthy();
  type Item = { id: string; summary: string };
  let complaintId = "";
  await expect
    .poll(
      async () => {
        const r = await request.get("/api/v1/complaints", { headers, params: { page_size: 50 } });
        const items = ((await r.json()) as { items: Item[] }).items;
        complaintId = items.find((c) => c.summary.includes(marker))?.id ?? "";
        return complaintId;
      },
      { timeout: 45_000, intervals: [2_000] },
    )
    .not.toBe("");

  // Panelde görünür ve mercie iletilir
  await login(page, "/sikayetler");
  await expect(page.getByRole("heading", { name: "Şikâyetler" })).toBeVisible();
  await page.getByRole("link", { name: new RegExp(marker) }).click();
  await expect(page).toHaveURL(new RegExp(`/sikayetler/${complaintId}$`));
  await page.getByRole("button", { name: "Mercie ilet" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Mercii").selectOption({ label: authorityName });
  await expect(dialog.getByText("Vatandaşın adı ve telefonu e-postaya eklenmez.")).toBeVisible();
  await dialog.getByRole("button", { name: "Mercie ilet" }).click();
  await expect(page.getByText("Şikâyet mercie iletildi")).toBeVisible();
  await expect(page.getByText("İletildi", { exact: true }).first()).toBeVisible();

  // Vatandaşa "iletildi" haberi simülatöre düşer
  const detail = (await (await request.get(`/api/v1/complaints/${complaintId}`, { headers })).json()) as {
    member: { id: string };
    status: string;
  };
  expect(detail.status).toBe("FORWARDED");
  await expect
    .poll(async () => {
      const r = await request.get(`/api/v1/simulator/conversations/${detail.member.id}`, { headers });
      return JSON.stringify(await r.json());
    })
    .toContain("ilgili kuruma iletildi");
});
