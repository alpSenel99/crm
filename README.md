# Parti CRM — WhatsApp Üye Yönetimi, Duyuru ve Karar Ağacı Platformu

Resmî **Meta WhatsApp Cloud API (v23.0)** tabanlı, self-hosted, Türkçe arayüzlü ve KVKK odaklı üye yönetim platformu.

> Durum: **Faz 1–5 tamamlandı** (altyapı ve RBAC, WhatsApp istemcisi ve üye CRM, kampanya ve karar ağacı motoru, Next.js yönetim paneli, canlıya hazırlık).
> Mimari plan: [docs/faz-1-mimari-plan.md](docs/faz-1-mimari-plan.md) · KVKK notları: [docs/kvkk-notlari.md](docs/kvkk-notlari.md)

> **Sadece denemek mi istiyorsunuz?** Paneli kendi Windows bilgisayarınızda adım adım açmak için:
> **[docs/kendi-bilgisayarinda-calistirma.md](docs/kendi-bilgisayarinda-calistirma.md)**.
> Gerçek kullanım (sunucu, alan adı, HTTPS): **[docs/canliya-gecis.md](docs/canliya-gecis.md)**.

## Gereksinimler

- Docker Desktop (Windows'ta WSL 2 arka ucu ile)

## Kurulum (PowerShell)

```powershell
Copy-Item .env.example .env
```

`.env` içindeki `SECRET_KEY` değerini değiştirin (production için `FIELD_ENCRYPTION_KEY` de zorunludur). Ardından:

```powershell
docker compose up --build
```

Bu komut sırasıyla:
1. PostgreSQL 17 ve Redis 7'yi başlatır (`crm` ve `crm_test` veritabanları oluşturulur),
2. `migrate` servisi ile `alembic upgrade head` + `python -m app.seed` çalıştırır,
3. API'yi (`http://localhost:8000`), Celery worker ve beat servislerini başlatır,
4. yönetim panelini derleyip `http://localhost:3000` adresinde açar (port `PANEL_PORT` ile değiştirilebilir).

İlk çalıştırmada oluşturulan kullanıcıların parolaları **yalnızca bir kez** `migrate` loguna yazılır:

```powershell
docker compose logs migrate
```

- Yönetim paneli: http://localhost:3000
- API dokümantasyonu: http://localhost:8000/docs
- Sağlık kontrolü: http://localhost:8000/health

## Testler

```powershell
docker compose exec backend pytest -q
```

Veritabanı gerektiren testler `crm_test` veritabanını her oturumda sıfırdan kurar (migration base → head → base → head).

## Demo kullanıcılar (`SEED_DEMO_DATA=true`)

| Rol | E-posta | Kapsam |
|---|---|---|
| Merkez Yöneticisi | `SEED_ADMIN_EMAIL` | Tümü |
| İl Sorumlusu | il.istanbul@example.org | İstanbul |
| İl Sorumlusu | il.ankara@example.org | Ankara |
| İlçe Sorumlusu | ilce.kadikoy@example.org | İstanbul / Kadıköy |
| İlçe Sorumlusu | ilce.cankaya@example.org | Ankara / Çankaya |
| Gönüllü | gonullu.kadikoy@example.org | Sadece atanan konuşmalar |

## Örnek istekler

```powershell
$login = Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/v1/auth/login -ContentType "application/json" -Body '{"email":"ilce.kadikoy@example.org","password":"<migrate logundaki parola>"}'
```

```powershell
Invoke-RestMethod -Uri http://localhost:8000/api/v1/auth/me -Headers @{ Authorization = "Bearer $($login.access_token)" }
```

### WhatsApp simülatörü (mock modu, Faz 2)

`WHATSAPP_MOCK_MODE=true` iken Meta'ya hiçbir istek gitmez. Gönderimler sahte `wamid.MOCK.…` kimliği alır,
`9999` ile biten numaralara gönderim 131026 hatasıyla başarısız sayılır. Simülatör, imzalı Meta webhook
gövdelerini gerçek webhook ucuna gönderir; yani üretimdeki kod yolu birebir çalışır.

```powershell
$h = @{ Authorization = "Bearer $($login.access_token)" }
```

```powershell
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/v1/simulator/inbound -Headers $h -ContentType "application/json" -Body '{"phone":"05321112233","text":"Merhaba"}'
```

Teslim durumları için `POST /api/v1/simulator/status` (`{"wamid": "...", "lifecycle": true}`) gönderilir.
Tüm uçlar: http://localhost:8000/docs

### Gerçek Meta hesabına geçiş

`.env` içinde `WHATSAPP_MOCK_MODE=false` yapın ve şu değerleri doldurun: `WHATSAPP_PHONE_NUMBER_ID`,
`WHATSAPP_BUSINESS_ACCOUNT_ID`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN`
ve (örnek medya yüklemesi için) `WHATSAPP_APP_ID`. Webhook adresi Meta panelinde
`https://<alan-adı>/api/v1/webhooks/whatsapp` olarak tanımlanır. `WHATSAPP_APP_SECRET` boşsa webhook 503 döner.

Meta'nın ücretsiz test numarasıyla adım adım kurulum (geliştirici hesabı, tünel, webhook, kalıcı anahtar):
**[docs/meta-kurulum.md](docs/meta-kurulum.md)**. Geliştirme için Cloudflare tüneli Docker'a eklidir
(`docker compose --profile tunnel up -d cloudflared`); panelde **Yönetim → WhatsApp bağlantısı** sayfası
her adımı kendiliğinden kontrol eder ve Meta'ya verilecek webhook adresini gösterir.

### Kampanyalar ve karar ağaçları (Faz 3)

- **Kampanya:** `POST /api/v1/campaigns` ile taslak oluşturulur. `GET /campaigns/{id}/audience` hedef
  kitleyi (rızalı / rızasız / geçersiz) ve eksikleri gösterir. `POST /campaigns/{id}/launch` gönderimi
  başlatır; `scheduled_at` gelecekteyse kampanya zamanlanır. Gönderimi `worker` servisi yapar.
  Hız sınırı kampanya başına `rate_limit_per_sec`, numara başına `WHATSAPP_GLOBAL_RATE_PER_SEC` değeridir.
  Geçici Meta hataları `CAMPAIGN_MAX_ATTEMPTS` kadar tekrar denenir. `beat` 30 saniyede bir zamanı gelen
  kampanyaları başlatır, takılan kampanyaları da yeniden kuyruğa alır.
- **Karar ağaçları:** Gelen her mesaj, yayınlanmış akışlara göre işlenir. Taslak `PUT /flows/{id}` ile
  düzenlenir, `POST /flows/{id}/publish` ile doğrulanıp yayınlanır. DURDUR ve BAŞLAT sistem akışlarıdır;
  kapatılamaz ve silinemez.
- **Gelen kutusu:** Konuşmalar `/api/v1/inbox/conversations` altındadır. Temsilci yanıt verdiğinde ya da
  konuşma birine atandığında bot o konuşmada susar. Konuşma kapatılınca üyenin sonraki mesajı bot ile
  yeni bir konuşma açar.

### Yönetim paneli (Faz 4)

Panel `frontend/` altındadır (Next.js 16, Tailwind, React Flow). Tarayıcı yalnızca panelle konuşur;
`/api/v1/*` istekleri panel sunucusu üzerinden backend'e aktarılır. Bu yüzden CORS gerekmez ve
yenileme çerezi httpOnly kalır. Erişim belirteci yalnızca bellekte tutulur. Menü, kullanıcının
izinlerine göre oluşur: yetkisi olmayan sayfa menüde görünmez, backend de isteği reddeder.

| Sayfa | İçerik |
|---|---|
| Genel bakış | Üye ve rıza sayıları, 14 günlük mesaj trafiği, ilçe dağılımı, son kampanyalar |
| Gelen kutusu | Ortak gelen kutusu: atama, 24 saat penceresi, şablonla yeniden açma, notlar |
| Görevler ve başvurular | Akışların açtığı görevler ve gönüllü başvuruları |
| Üyeler / Segmentler / İçe aktarma | Üye CRM, kayıtlı filtreler, CSV/Excel içe ve dışa aktarma |
| Şablonlar | Meta kurallarıyla anlık doğrulama ve telefon önizlemesi |
| Kampanyalar | Hedef kitle kontrolü, başlatma, duraklatma ve teslim raporu |
| Karar ağaçları | Sürükle-bırak akış editörü: anlık doğrulama, taslak, yayınlama ve sürüm |
| WhatsApp simülatörü | Mock modunda üye gibi mesaj ve buton yanıtı gönderme |
| KVKK işlemleri | Veri dökümü (erişim hakkı) ve anonimleştirme (unutulma hakkı) |
| Kullanıcılar / Denetim kaydı / Hesabım | Kullanıcı yönetimi, değiştirilemez işlem kaydı, iki adımlı doğrulama kurulumu |

Geliştirme sırasında panel, backend Docker'da çalışırken yerelde de açılabilir:

```powershell
npm --prefix frontend install
npm --prefix frontend run dev
```

Backend API'si değişirse tipleri yeniden üretin: `npm --prefix frontend run gen:api`.
Kontroller (`frontend/` içinde): `npx tsc --noEmit` ve `npm run lint`.

## Canlıya geçiş (Faz 5)

Kendi sunucunuzda alan adı ve HTTPS ile yayına alma, otomatik şifreli yedekler, geri yükleme, sistem sağlığı
uyarıları ve isteğe bağlı hata izleme: **[docs/canliya-gecis.md](docs/canliya-gecis.md)**.

```bash
python3 ops/env_olustur.py --alan-adi panel.ornek.org --eposta it@ornek.org
docker compose --env-file .env.production -f docker-compose.prod.yml up -d --build
```

Panel için uçtan uca tarayıcı testleri: `frontend/` içinde `npm run e2e` (ayrıntı kılavuzda).

## Şikâyet asistanı ve mercie e-posta

WhatsApp'tan gelen şikâyetleri yapay zekâ destekli asistan karşılar (fotoğraf/video kanıtlarıyla), panelde
**Şikâyetler** sayfasında görevli inceler, kuruma e-postayla iletir ve vatandaşa durum haberi gider. Ayarlar
(yapay zekâ anahtarı, bütçe, otomatik cevap, SMTP, `sikayet_durumu` şablonu):
**[docs/canliya-gecis.md](docs/canliya-gecis.md#şikâyet-asistanı-ve-e-posta)** · KVKK:
[docs/kvkk-notlari.md](docs/kvkk-notlari.md#şikâyet-asistanı-ve-mercie-e-posta).

## Proje yapısı

```
backend/
  app/
    core/       ayarlar, güvenlik (Argon2id, JWT), TOTP, şifreleme, loglama
    db/         SQLAlchemy taban sınıfları ve oturum
    models/     24 tablo (bölge, kullanıcı, üye, şablon, kampanya, gelen kutusu, karar ağacı, denetim)
    rbac/       rol→izin matrisi ve bölge kapsamı (scope_query)
    services/   audit, auth, kullanıcılar, üyeler, segmentler, içe/dışa aktarma, mesajlaşma, webhook, medya
    whatsapp/   Meta Cloud API v23.0 istemcisi + mock, payload üreticileri, şablon kuralları, imza
    flows/      karar ağacı grafiği doğrulayıcı ve çalışma motoru
    api/v1/     auth, users, regions, audit-logs, members, segments, import-jobs, templates, media,
                messages, webhooks, simulator, campaigns, flows, inbox, notifications, tasks,
                volunteer-applications
    seed/       81 il / 973 ilçe, 9 şablon, 3 karar ağacı, demo veriler
    workers/    Celery: kampanya gönderimi, zamanlayıcı, akış süresi dolumu, sistem sağlığı kontrolü
  alembic/      migration'lar
  tests/
frontend/
  e2e/            Playwright uçtan uca testleri
  src/app/        sayfalar: (panel)/ altında her sayfa page.tsx + view.tsx
  src/components/ arayüz bileşenleri: shell, ui, members, templates, campaigns, inbox, flows, wa
  src/lib/        API istemcisi (OpenAPI tipli), oturum, etiketler, yardımcılar
ops/
  caddy/          canlı ters vekil ve HTTPS ayarı
  backup/         yedekleme servisi (yedek simdi | liste | geri-yukle)
  env_olustur.py  canlı ortam ayar dosyası üretici
```

## Yol haritası

- **Faz 2 (tamam):** Meta Cloud API istemcisi, mock/simülatör modu, imza doğrulamalı webhook, Üye CRM + CSV/Excel içe/dışa aktarma
- **Faz 3 (tamam):** Celery kampanya kuyruğu (KVKK opt-in kapısı, hız sınırı, tekrar deneme), karar ağacı motoru, ortak gelen kutusu API'leri
- **Faz 4 (tamam):** Next.js yönetim paneli: üye CRM, şablon önizleme, kampanya raporu, gelen kutusu, akış editörü, KVKK ve kullanıcı ekranları
- **Faz 5 (tamam):** canlı kurulum (Caddy + HTTPS, kapalı iç servisler, root olmayan süreçler), anahtar üretici, şifreli otomatik yedek ve geri yükleme, sistem sağlığı uyarıları, isteğe bağlı Sentry/GlitchTip, Playwright uçtan uca testleri
