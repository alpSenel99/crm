# Canlıya geçiş

Bu kılavuz paneli kendi sunucunuzda, kendi alan adınızla ve HTTPS ile yayına almayı anlatır. Gerçek
WhatsApp numarasını bağlamak ayrı bir iştir: [meta-kurulum.md](meta-kurulum.md).

Canlı kurulumda dışarıya yalnızca 80 ve 443 portları açılır. Panel, API ve Meta webhook'u aynı adresten
yayınlanır (`https://panel.ornek.org`). Veritabanı, Redis ve arka uç sunucunun iç ağında kalır.

## 1. Sunucu

- Linux sunucu (Ubuntu 24.04 önerilir), en az 2 çekirdek, 4 GB bellek, 40 GB disk.
- KVKK açısından sunucunun Türkiye'de ya da yeterli koruma sağlanan bir ülkede olması, yurt dışına
  aktarım için gerekli izin ve taahhütlerin alınmış olması gerekir. Hukuk biriminize danışın.
- Docker Engine ve Docker Compose eklentisi: <https://docs.docker.com/engine/install/ubuntu/>
- Güvenlik duvarında yalnızca 22 (SSH), 80 ve 443 açık olsun:

  ```bash
  sudo ufw allow OpenSSH && sudo ufw allow 80,443/tcp && sudo ufw allow 443/udp && sudo ufw enable
  ```

- SSH için parola yerine anahtarla giriş kullanın ve root girişini kapatın.

## 2. Alan adı

Alan adı sağlayıcınızın DNS panelinde, panelin adresi için sunucunun IP adresini gösteren bir **A kaydı**
oluşturun (örn. `panel.ornek.org → 203.0.113.10`). Kaydın yayılmasını bekleyin:

```bash
dig +short panel.ornek.org
```

HTTPS sertifikası ilk açılışta Let's Encrypt'ten kendiliğinden alınır ve yenilenir. Bunun için alan adının
sunucuyu göstermesi ve 80/443 portlarının açık olması yeterlidir.

## 3. Kodu indirin ve ayar dosyasını üretin

```bash
git clone https://github.com/alpSenel99/crm.git && cd crm
python3 ops/env_olustur.py --alan-adi panel.ornek.org --eposta it@ornek.org
```

Bu komut `.env.production` dosyasını güçlü, rastgele anahtarlarla oluşturur. Anahtarlar ekrana yazılmaz.

> **Bu dosyanın bir kopyasını parola yöneticisinde ya da kasada saklayın.** İçindeki
> `FIELD_ENCRYPTION_KEY` kaybolursa iki adımlı doğrulama kayıtları, `BACKUP_PASSPHRASE` kaybolursa
> yedekler açılamaz. Dosya GitHub'a gönderilmez (`.gitignore`); kimseyle e-postayla ya da sohbetle
> paylaşmayın.

Dosyada değiştirmek isteyebileceğiniz ayarlar:

| Ayar | Varsayılan | Açıklama |
| --- | --- | --- |
| `WHATSAPP_MOCK_MODE` | `true` | Meta hesabı hazır olunca `false` yapıp Meta bilgilerini girin |
| `REQUIRE_2FA_FOR_SUPER_ADMIN` | `true` | Merkez yöneticileri iki adımlı doğrulama kurmadan giremez |
| `BACKUP_KEEP_DAYS` | `14` | Kaç günlük yedek tutulacağı (KVKK saklama politikanıza göre) |
| `SENTRY_DSN` | boş | Hata izleme adresi; aşağıdaki "İzleme" bölümüne bakın |

Canlı ortamda arka uç bazı güvensiz ayarlarla açılmayı reddeder: örnek `SECRET_KEY`, boş
`FIELD_ENCRYPTION_KEY`, `SEED_DEMO_DATA=true` ya da gerçek modda eksik Meta anahtarları.

## 4. Başlatın

```bash
docker compose --env-file .env.production -f docker-compose.prod.yml up -d --build
docker compose --env-file .env.production -f docker-compose.prod.yml ps
```

İlk açılışta veritabanı tabloları, 81 il / 973 ilçe ve hazır şablonlar yüklenir. Demo üye yüklenmez.

İlk merkez yöneticisinin parolası rastgele üretilir ve kurulum loguna **bir kez** yazılır:

```bash
docker compose --env-file .env.production -f docker-compose.prod.yml logs migrate
```

`https://panel.ornek.org` adresinden bu e-posta ve parolayla girin. Panel sizden iki adımlı doğrulama
kurmanızı ister. Ardından **Hesabım** sayfasından parolanızı değiştirin.

Kolaylık için komutları kısaltabilirsiniz:

```bash
alias crm='docker compose --env-file .env.production -f docker-compose.prod.yml'
crm ps
```

## 5. WhatsApp'ı bağlayın

[meta-kurulum.md](meta-kurulum.md) kılavuzundaki adımları izleyin. Canlı kurulumda tünele gerek yoktur:
Meta'daki webhook adresi doğrudan

```
https://panel.ornek.org/api/v1/webhooks/whatsapp
```

olur. Doğrulama anahtarı (`WHATSAPP_VERIFY_TOKEN`) `.env.production` dosyasında hazır üretilmiştir. Meta
bilgilerini girip `WHATSAPP_MOCK_MODE=false` yaptıktan sonra:

```bash
crm up -d --force-recreate backend worker beat
```

Panelde **WhatsApp bağlantısı** sayfası her adımı kontrol eder. Meta'da kalıcı erişim anahtarı (System
User token) kullanın; geçici anahtar 24 saatte biter.

## Şikâyet asistanı ve e-posta

Vatandaşın WhatsApp'tan yazdığı şikâyetleri yapay zekâ destekli asistan karşılar, şikâyet kaydı açar ve
görevli panelde **Şikâyetler** sayfasından şikâyeti ilgili kuruma (mercie) e-postayla iletir. Aşağıdaki
ayarlar `.env.production` dosyasındadır (`ops/env_olustur.py` hepsini yorumlarıyla yazar). Değiştirdikten
sonra `crm up -d --force-recreate backend worker beat` çalıştırın.

**Yapay zekâ**

- `AI_PROVIDER=anthropic` ve `ANTHROPIC_API_KEY=` (Anthropic konsolundan alınan anahtar). Üretilen dosyada
  anahtar boştur; hat mock iken uygulama böyle de açılır. `WHATSAPP_MOCK_MODE=false` yapmadan önce anahtarı
  yazın: gerçek hatta anahtar yoksa ya da `AI_PROVIDER=mock` ise uygulama açılmaz (sahte yapay zekâ gerçek
  vatandaşa cevap vermesin diye).
- `AI_MONTHLY_BUDGET_USD=50`: aylık harcama sınırı (ABD doları, İstanbul saatiyle takvim ayı). Sınır dolunca
  asistan yapay zekâyı çağırmaz; vatandaşa sabit "mesajınızı aldık" cevabı gider, şikâyet incelemeye düşer.
  Harcama **Sistem sağlığı** sayfasında görünür.
- `AI_MODEL`, `AI_PRICE_IN_PER_MTOK`, `AI_PRICE_OUT_PER_MTOK`: model ve milyon token başına fiyat (ABD
  doları). Harcama bu fiyatlarla hesaplanır; modeli değiştirirseniz fiyatları da güncelleyin.
- `ASSISTANT_AUTO_REPLY=false` **ilk hafta**: asistanın her cevabı taslak olarak bekler, görevli şikâyet
  ekranından kontrol edip gönderir. Cevaplar bir hafta boyunca tutarlı çıkarsa `true` yapın; o zaman yalnızca
  emin olduğu rutin cevapları kendisi gönderir, hassas ve belirsiz mesajlar yine görevliye düşer.

**E-posta (SMTP)**

- `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_STARTTLS`: kurumsal e-posta
  sağlayıcınızın bilgileri (587 için `SMTP_STARTTLS=true`, 465 için `false`). `SMTP_HOST` boşken gerçek
  hatta şikâyet iletilemez; panel "E-posta (SMTP) yapılandırılmamış" hatası verir ve şikâyet değişmez.
- Deneme gönderimi (adresi kendi adresinizle değiştirin):

  ```bash
  crm exec backend python -c "import asyncio; from app.core.config import get_settings; \
  from app.services.mailer import AioSmtpMailer; \
  print(asyncio.run(AioSmtpMailer(get_settings()).send(to='siz@ornek.org', subject='CRM SMTP denemesi', body='Deneme', attachments=[])))"
  ```

  Ekrana `<...@...>` biçiminde bir ileti kimliği yazılır ve e-posta gelir. Hata çıkarsa kullanıcı adı,
  parola, port ve STARTTLS ayarını kontrol edin. Ardından panelde kendi adresinizle bir deneme merciisi açıp
  bir deneme şikâyetini iletin.

**Vatandaşa durum haberi**

- Şikâyet iletildiğinde, cevaplandığında ya da çözüldüğünde vatandaşa haber gider. 24 saatlik görüşme
  penceresi açıksa düz metin, kapalıysa `sikayet_durumu` şablonu kullanılır.
- Panelde **Şablonlar** sayfasında `sikayet_durumu` şablonunu açıp **Meta onayına gönder** deyin. Şablon
  onaylanana kadar pencere dışındaki haberler gönderilemez: durum yine değişir, panel yalnızca bir uyarı
  gösterir ve hata denetim kaydına yazılır.

**Bölge**

- `WHATSAPP_DEFAULT_DISTRICT=İstanbul/Bakırköy`: bölgesi bilinmeyen kişiler bu numaraya yazdığında bu
  ilçeye düşer (şikâyetler bu ilçenin yöneticilerine gider). Boş bırakılırsa kapalıdır.

## 6. Yedekleme

`backup` servisi her gün veritabanının ve yüklenen medya dosyalarının yedeğini sunucudaki `./backups`
klasörüne alır. Yedekler `BACKUP_PASSPHRASE` ile AES-256 şifrelenir. `BACKUP_KEEP_DAYS` günden eski yedekler
silinir.

```bash
crm exec backup yedek liste    # yedekleri göster
crm exec backup yedek simdi    # hemen yedek al
```

**Yedekleri sunucunun dışına da kopyalayın.** Sunucu kaybolursa içindeki yedekler de kaybolur. Örneğin
her gece başka bir makineden çekin:

```bash
rsync -a --delete kullanici@sunucu:/home/kullanici/crm/backups/ /yedek/crm/
```

### Geri yükleme denemesi

Bir yedeğin gerçekten açılabildiğini canlı veriye dokunmadan ayda bir deneyin. Yedek ayrı bir deneme
veritabanına açılır ve üye sayısı yazılır:

```bash
crm exec backup yedek geri-yukle crm-20270101-030000.tar.gpg crm_deneme
crm exec postgres dropdb -U crm crm_deneme
```

### Gerçek geri yükleme

Canlı verinin **üzerine yazar**. Önce uygulamayı durdurun:

```bash
crm stop backend worker beat frontend
crm exec backup yedek geri-yukle crm-20270101-030000.tar.gpg
crm start backend worker beat frontend
```

Sunucu tamamen kaybolduysa: yeni sunucuda 1–3. adımları uygulayın, sakladığınız **eski**
`.env.production` dosyasını geri koyun (yenisini üretmeyin), yedek dosyasını `backups/` klasörüne
kopyalayın, `crm up -d postgres backup` ile yalnızca veritabanını ve yedek servisini başlatıp yukarıdaki
geri yükleme komutunu çalıştırın, sonra `crm up -d` ile her şeyi açın.

## 7. İzleme

Panelde **Yönetim → Sistem sağlığı** sayfası şunları gösterir. Aynı kontroller 5 dakikada bir arka planda
çalışır; bir sorun çıkınca merkez yöneticilerine **Bildirimler** altında uyarı düşer (aynı sorun için en
fazla 6 saatte bir).

- Arka plan işleri çalışıyor mu (kampanya gönderimi ve zamanlanmış işler)
- İş kuyruğunda biriken iş sayısı
- Meta erişim anahtarının geçerliliği (gerçek modda)
- Son 1 saatte başarısız WhatsApp gönderimlerinin oranı
- İşlenemeyen gelen mesajlar
- Son başarılı yedeğin zamanı

**Hata izleme (isteğe bağlı).** Beklenmeyen hataları bir yerde toplamak için [Sentry](https://sentry.io)
ya da kendi sunucunuzda çalışan [GlitchTip](https://glitchtip.com) kullanabilirsiniz. Proje adresini
`.env.production` dosyasında `SENTRY_DSN` olarak girip `crm up -d --force-recreate backend worker beat`
çalıştırın. KVKK gereği izleme sunucusuna kişisel veri gönderilmez: istek gövdeleri, çerezler ve kullanıcı
bilgileri atılır, telefon numaraları maskelenir. Kişisel verinin yurt dışına çıkmaması için GlitchTip'i
kendi sunucunuzda çalıştırmanız önerilir.

**Sunucu dışından kontrol.** Sunucunun tamamen kapanmasını panel kendisi bildiremez. Ücretsiz bir
çalışma süresi izleme hizmetiyle (örn. UptimeRobot) `https://panel.ornek.org/giris` adresini 5 dakikada
bir kontrol ettirip e-posta uyarısı alın.

Loglar:

```bash
crm logs -f --tail 100 backend worker
```

Loglarda telefon numaraları maskelidir. Log dosyaları servis başına 100 MB ile sınırlıdır.

## 8. Güncelleme

```bash
crm exec backup yedek simdi     # önce yedek
git pull
crm up -d --build
```

Veritabanı değişiklikleri `migrate` servisiyle kendiliğinden uygulanır.

## 9. Uçtan uca testler

Panelin temel akışlarını (giriş, sistem sağlığı, akış yayınlama, kampanya başlatma) gerçek bir tarayıcıda
deneyen testler `frontend/e2e/` altındadır. **Yalnızca geliştirme ya da deneme kurulumunda çalıştırın**:
kampanya testi gerçekten gönderim başlatır (WhatsApp test modunda değilse kendini atlar).

```powershell
cd frontend
$env:E2E_EMAIL="panel-super@example.com"; $env:E2E_PASSWORD="<deneme hesabının parolası>"
npm run e2e
```

Varsayılan olarak bilgisayardaki Chrome kullanılır. Başka adres için `E2E_BASE_URL` verin.

## Kontrol listesi

- [ ] Alan adı sunucuyu gösteriyor, 80/443 açık, diğer portlar kapalı
- [ ] `.env.production` üretildi ve bir kopyası güvenli yerde
- [ ] İlk yönetici girdi, parolasını değiştirdi, iki adımlı doğrulamayı kurdu
- [ ] Diğer kullanıcılar kendi bölge ve rolleriyle açıldı
- [ ] İlk yedek alındı (`yedek liste`) ve bir geri yükleme denemesi yapıldı
- [ ] Yedekler sunucu dışına kopyalanıyor
- [ ] Sunucu dışından çalışma süresi izleme kuruldu
- [ ] Meta: kalıcı erişim anahtarı, webhook doğrulandı, şablonlar (`sikayet_durumu` dahil) onaylandı
- [ ] Şikâyet asistanı: `ANTHROPIC_API_KEY` yazıldı, ilk hafta `ASSISTANT_AUTO_REPLY=false`
- [ ] SMTP ayarlandı ve deneme e-postası geldi
- [ ] KVKK: aydınlatma metni ve açık rıza metinleri hukuk biriminden onaylı
