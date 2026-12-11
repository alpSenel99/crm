# Gerçek WhatsApp ile test: Meta kurulum kılavuzu

Bu kılavuz, paneli Meta'nın **ücretsiz test numarasıyla** gerçek WhatsApp'a bağlamayı anlatır.
Şirket kurmak, işletme doğrulaması yaptırmak ya da yeni hat almak gerekmez. Test numarası en fazla
**5 kayıtlı telefona** mesaj gönderebilir; kendi telefonunuzla denemek için yeterlidir.

Her adımın tamamlanıp tamamlanmadığını panelde **Yönetim → WhatsApp bağlantısı** sayfası kendiliğinden
gösterir (yalnızca merkez yöneticisi görür). Takıldığınız yerde önce o sayfaya bakın.

Toplam süre: yaklaşık 30–45 dakika.

---

## 1. Meta geliştirici hesabı ve uygulama

1. <https://developers.facebook.com> adresine Facebook hesabınızla girin; ilk girişte geliştirici kaydını
   tamamlayın (telefon doğrulaması istenir).
2. Sağ üstten **My Apps → Create App**.
3. Kullanım amacı sorulursa **Connect with customers through WhatsApp**; uygulama tipi sorulursa
   **Other → Business** seçin. İşletme hesabı (Business portfolio) sorulursa test için bağlamadan geçebilirsiniz.
4. Uygulama açılınca sol menüde **WhatsApp** görünür; görünmüyorsa ana sayfadaki WhatsApp kutusunda **Set up**.

> **"You can't make this change at the moment" uyarısı:** Meta, hesaba tanımadığı bir cihazdan iletişim
> bilgisi eklenmesini geçici olarak engelliyor. Kayıtta Facebook hesabınıza **zaten kayıtlı** e-postayı
> seçin, iki adımlı doğrulamayı açın ve 1–2 gün sonra tekrar deneyin. Daha hızlı yol: hesabı eski ve
> sorunsuz bir ekip arkadaşı uygulamayı açsın, sonra **App roles → Roles** sayfasından sizi
> **Administrator** olarak eklesin.

## 2. Meta'dan alınacak bilgiler

| `.env` anahtarı | Nereden alınır |
|---|---|
| `WHATSAPP_PHONE_NUMBER_ID` | WhatsApp → **API Setup** → "Phone number ID" |
| `WHATSAPP_BUSINESS_ACCOUNT_ID` | WhatsApp → **API Setup** → "WhatsApp Business Account ID" |
| `WHATSAPP_ACCESS_TOKEN` | WhatsApp → **API Setup** → "Generate access token" (24 saat geçerli; bkz. 7. adım) |
| `WHATSAPP_APP_SECRET` | **App settings → Basic** → "App secret" → Show |
| `WHATSAPP_VERIFY_TOKEN` | Meta vermez; kendiniz uydurun (uzun, rastgele bir kelime) |
| `WHATSAPP_APP_ID` | **App settings → Basic** → "App ID" (yalnızca görselli/videolu şablonlar için) |

Aynı **API Setup** sayfasında **To** kutusuna kendi telefon numaranızı ekleyip WhatsApp'a gelen kodla
doğrulayın. Test numarası yalnızca burada doğrulanmış numaralara mesaj atabilir.

## 3. `.env` dosyası

Proje klasöründeki `.env` dosyasını açıp şu satırları doldurun:

```
WHATSAPP_MOCK_MODE=false
WHATSAPP_PHONE_NUMBER_ID=...
WHATSAPP_BUSINESS_ACCOUNT_ID=...
WHATSAPP_ACCESS_TOKEN=...
WHATSAPP_APP_SECRET=...
WHATSAPP_VERIFY_TOKEN=...
WHATSAPP_APP_ID=...
```

İsterseniz `WHATSAPP_DEFAULT_DISTRICT=İstanbul/Bakırköy` satırını da ekleyin. Bu numaraya ilk kez yazan
(ya da bölgesi boş olan) kişiler o ilçeye atanır; böylece ilçe yöneticisi onları görür. İl ve ilçe adı
panelde görünenle birebir aynı yazılmalıdır; eşleşmezse kişiler bölgesiz kalır ve arka uç logunda hata görünür.

> ⚠️ Bu değerleri **hiçbir zaman** koda, GitHub'a, sohbete ya da ekran görüntüsüne koymayın.
> `.env` dosyası `.gitignore` içindedir ve depoya gitmez.

Arka ucu yeni ayarlarla yeniden başlatın:

```powershell
docker compose up -d --force-recreate backend worker beat
```

Panelde **WhatsApp bağlantısı** sayfasında 1., 2. ve 3. adımlar yeşile dönmeli. 3. adım kırmızıysa
sayfadaki açıklama sorunu söyler (en sık: anahtarın süresi dolmuş ya da kimlik başka uygulamaya ait).

## 4. Tünel: bilgisayarı internete açmak

Üyelerin yazdığı mesajları Meta bu bilgisayara iletebilmek için herkese açık bir **https** adresine
ihtiyaç duyar. Geliştirme için Cloudflare'in ücretsiz tüneli Docker'a eklidir:

```powershell
docker compose --profile tunnel up -d cloudflared
```

Birkaç saniye içinde panelin **WhatsApp bağlantısı** sayfasında Meta'ya verilecek adres belirir
(`https://….trycloudflare.com/api/v1/webhooks/whatsapp`). **Kopyala** düğmesiyle alın.

- Adres tünel her yeniden açıldığında **değişir**; o zaman Meta'daki adresi de güncelleyin.
- Tünel açıkken panel de internetten erişilebilir olur. Testi bitirince kapatın:

```powershell
docker compose stop cloudflared
```

## 5. Webhook'u Meta'ya tanıtmak

Meta'da **WhatsApp → Configuration → Webhook → Edit**:

- **Callback URL:** panelden kopyaladığınız adres
- **Verify token:** `.env` dosyasındaki `WHATSAPP_VERIFY_TOKEN` değerinin aynısı

**Verify and save** deyin. Sonra aynı sayfada **Webhook fields → messages → Subscribe**.

## 6. Deneme

1. Panelde **Üyeler → Üye ekle** ile kendi numaranızı **rıza var** olarak ekleyin.
2. Telefonunuzdan Meta'nın test numarasına WhatsApp'tan bir mesaj yazın. Panelin **Gelen kutusu**'na
   düşmeli; **WhatsApp bağlantısı** sayfasının 5. adımı yeşile döner. O kelimeyle yayında olan bir
   karar ağacı varsa bot cevap verir.
3. Gelen kutusundan cevap yazın; telefonunuza gelmeli. Üye son 24 saat içinde yazdıysa serbest metin
   gönderilebilir, aksi hâlde yalnızca onaylı şablon.
4. **Şablonlar**'da bir şablonu **Meta onayına gönderin**; birkaç dakika sonra **Durumu güncelle** ile
   onayı çekin. Onaylanınca o şablonla kendinize küçük bir kampanya gönderin.

Not: Gerçek modda **WhatsApp simülatörü** kapanır; mesajlar artık yalnızca gerçek telefonlardan gelir.
Simülatöre dönmek için `WHATSAPP_MOCK_MODE=true` yapıp arka ucu yeniden başlatın.

## 7. Kalıcı erişim anahtarı (24 saatten uzun test için)

API Setup sayfasındaki anahtar 24 saatte biter (panelde 3. adım "süresi dolmuş" der). Kalıcı anahtar için:

1. <https://business.facebook.com> → **Ayarlar → Kullanıcılar → Sistem kullanıcıları → Ekle** (rol: Yönetici).
2. Sistem kullanıcısına uygulamayı ve WhatsApp hesabını **Varlık ekle** ile atayın (tam yetki).
3. **Token oluştur** → uygulamayı seçin → izinler: `whatsapp_business_messaging`,
   `whatsapp_business_management` → süre: **Hiçbir zaman**.
4. Yeni anahtarı `.env` içindeki `WHATSAPP_ACCESS_TOKEN` satırına yazıp arka ucu yeniden başlatın.

## Canlıya geçiş (test değil, gerçek üyeler)

Test numarası yalnızca 5 kayıtlı telefona yazabilir. Gerçek üyelere ulaşmak için:

- Partinin kendi numarası (başka bir WhatsApp hesabında kullanılmayan bir hat),
- Meta işletme doğrulaması ve görünen ad onayı,
- Tünel yerine sunucunun kendi alan adı (`https://<alan-adı>/api/v1/webhooks/whatsapp`) ve HTTPS,
- Güçlü, yeni üretilmiş `SECRET_KEY` ve `FIELD_ENCRYPTION_KEY`.

Bunlar "Faz 5: canlıya hazırlık" kapsamındadır.
