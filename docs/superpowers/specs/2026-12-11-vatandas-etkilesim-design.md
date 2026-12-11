# Vatandaş etkileşimi: yapay zekâlı şikâyet, kişiye özel görsel ve fırsat bildirimleri

Tarih: 2026-12-11 · Durum: taslak, onay bekliyor

## 1. Amaç ve neden

Zafer Partisi Bakırköy şubesi, ilçedeki vatandaşlarla tek yönlü duyurunun ötesinde **karşılıklı ve canlı** bir
ilişki kurmak istiyor. Kanal, şube adına tüzel kişilik olarak alınmış ve Meta onaylı **WhatsApp numarası**.
Ayrı bir mobil uygulama yok; her şey bu numara ve mevcut yönetim paneli üzerinden yürür.

Üç yetenek isteniyor:

1. **Şikâyet:** Vatandaş derdini yazar, fotoğraf ya da video ekler. Sistem yapay zekâyla şikâyeti anlar,
   vatandaşa uygun bir cevap verir, gerekiyorsa şikâyeti ilgili merciye e-postayla iletir ve süreci
   takip eder.
2. **Kişiye özel görsel ve video:** Örneğin bayramlarda vatandaşa, adının yazılı olduğu bir tebrik
   görseli ya da kısa bir video gönderilir.
3. **Fırsat ve olay bildirimleri:** Sistem belediye duyurularını ve haber sitelerini takip eder; burs, iş
   ilanı, ücretsiz kurs gibi fırsatları ya da önemli olayları, ilgili vatandaşlara gönderir.

Başlangıç ölçeği: yaklaşık **500 vatandaş**, tek ilçe (Bakırköy).

## 2. Hedefler, hedef dışı olanlar, istenmeyenler

**Hedefler**
- Vatandaşın şikâyetine dakikalar içinde anlamlı, şikâyete özgü bir ilk cevap
- Her şikâyetin panelde izlenebilir bir kayıt olması (kanıt dosyalarıyla birlikte)
- Mercie iletimin görevli onayıyla ve tek tıkla yapılması
- Bildirimlerin kişinin mahallesine ve durumuna göre seçilmesi

**Hedef dışı (bu iş kapsamında değil)**
- Ayrı bir mobil uygulama (App Store / Google Play)
- Mercilerden gelen e-posta cevaplarının panele otomatik düşmesi (görevli durumu elle günceller)
- Her vatandaş için yapay zekâyla ayrı ayrı görsel/video üretimi (bkz. 5.3)
- Bakırköy dışındaki ilçelere açılış (yapı izin vermeli ama denenmeyecek)

**İstenmeyenler (teknik olarak çalışsa bile başarısızlık sayılır)**
- Yapay zekânın partinin adına siyasi açıdan sorunlu, yanlış ya da söz veren bir cümle göndermesi
- Vatandaşların bildirimle boğulması, numaranın Meta kalite puanının düşmesi
- Vatandaşın kişisel verisinin izinsiz bir kuruma ya da yapay zekâ servisine gitmesi
- Haber içeriğinin kopyalanarak telif ihlali yapılması

## 3. Kısıtlar

- **Resmî Meta WhatsApp Cloud API** kullanılır; gayriresmî kütüphane yok (proje kuralı).
- **Anahtarlar `.env` üzerinden** yönetilir, koda yazılmaz (proje kuralı). Yeni anahtarlar: yapay zekâ
  servis anahtarları, SMTP bilgileri.
- **WhatsApp 24 saat kuralı:** Vatandaşın son mesajından sonraki 24 saat içinde serbest mesaj atılabilir.
  Bu sürenin dışındaki her mesaj (bildirim, günler sonra "şikâyetiniz çözüldü" haberi, bayram tebriği)
  **Meta onaylı bir şablonla** gitmek zorundadır. Bu tür mesajlar Meta tarafından ücretlendirilir.
- **KVKK:**
  - Yapay zekâ servisine giden metinden kişisel bilgiler ayıklanır.
  - Merciye giden e-postada vatandaşın kimliği varsayılan olarak yer almaz.
  - Bildirimler açık izin (opt-in) ister.
  - Aydınlatma metni hukuk biriminden onaylanmalıdır.
- Mevcut sistem yapısı korunur:
  - Bölge yetkisi: il, ilçe ve gönüllü.
  - Denetim kaydı.
  - Opt-in kapısı.
  - Kampanya hız sınırı.

## 4. Yaklaşımlar

| | Yaklaşım | Artısı | Eksisi |
|---|---|---|---|
| **A (seçildi)** | Mevcut panelin içine, bulut yapay zekâ servisiyle (metin için Claude, görsel için bir görsel üretim servisi) | Türkçede en iyi kalite, 500 kişi için ayda birkaç on dolar, ek donanım yok, en hızlı kurulum | Metin yurt dışındaki servise gider; kişisel bilgiler ayıklanarak ve aydınlatma metniyle yönetilir |
| B | Mevcut panelin içine, açık kaynak model partinin kendi sunucusunda | Hiçbir veri dışarı çıkmaz | Ekran kartlı sunucu (aylık yüksek maliyet), zayıf Türkçe, görsel üretimi ağır |
| C | Hazır bir WhatsApp yapay zekâ sohbet platformu | Bot kısmı hızlı kurulur | Veri üçüncü firmada; panel, mercii e-postası ve bölge sistemiyle zayıf bağ; bir numara iki sisteme bağlanamaz |

**Seçim: A.** Kullanıcı A'yı seçti. Mevcut sistemin üstüne inşa edilir, ölçeğe göre en ucuz ve kaliteli
yol budur. Yapay zekâ çağrıları tek bir "sağlayıcı" katmanından geçer; ileride B'ye geçmek gerekirse
yalnızca bu katman değişir.

## 5. Kararlaştırılanlar

### 5.1 Şikâyet akışı (kullanıcıyla kararlaştırıldı)

1. Vatandaş numaraya yazar, isterse fotoğraf ya da video ekler.
2. **Medya indirilir ve saklanır.** Bugün gelen medyanın yalnızca Meta kimliği tutuluyor (`webhook.py`,
   `_parse_inbound`). Meta dosyaları bir süre sonra sildiği için dosya hemen indirilip medya alanına
   kaydedilmelidir.
3. Yapay zekâ mesajı okur ve şunları çıkarır:
   - konu (kategori)
   - yer: mahalle, sokak
   - aciliyet
   - önerilen mercii
   - vatandaşa gidecek cevabın taslağı

   Eksik bilgi varsa (yer belli değil, kanıt yok) vatandaşa kısa bir soru sorar.
4. **İnsan denetimi:**
   - Rutin bir konuysa ve yapay zekâ eminse cevap doğrudan gönderilir.
   - Hassas bir konu varsa, yapay zekâ emin değilse ya da siyasi/kişisel bir içerik söz konusuysa cevap
     **taslak** olarak görevliye düşer; görevli düzenleyip gönderir.
5. Panelde her şikâyet bir **kayıt** olur. Durumları: **Yeni → İletildi → Cevap geldi → Çözüldü**
   (ayrıca **Kapatıldı / İlgisiz**).
6. **Mercie iletim (e-posta + görevli takibi, kullanıcıyla kararlaştırıldı):**
   - Yapay zekâ mercie gidecek e-postayı hazırlar.
   - Görevli kontrol eder ve tek tıkla gönderir. Fotoğraflar ekte gider.
   - Takip görevlidedir: merciden gelen cevabı okur ve durumu panelden günceller.
7. **Vatandaşa durum bildirimi:**
   - Durum değişince vatandaşa haber verilir.
   - 24 saat penceresi kapalıysa haber onaylı bir "şikâyet durumu" şablonuyla gider.

### 5.2 Mercii rehberi ve e-posta (önerildi, kullanıcı itiraz etmedi)

- Panelde mercii listesi tutulur: Bakırköy Belediyesi birimleri, İBB, İSKİ, İGDAŞ, BEDAŞ, zabıta gibi.
  Her kaydın e-posta adresi ve hangi konulara baktığı yazılır. Listeyi şube görevlisi doldurur;
  **yapay zekâ adres uydurmaz**, yalnızca bu listeden seçer.
- E-postalar şubenin kendi adresinden, SMTP ile gider. Cevaplar şubenin gelen kutusuna düşer.
- Merciye giden e-postada vatandaşın adı ve telefonu **varsayılan olarak yoktur**. Vatandaş açıkça izin
  verirse eklenir; izin kayıt altına alınır.

### 5.3 Kişiye özel görsel ve video (kullanıcıyla kararlaştırıldı)

- **Tasarım bir kez, isim her kişiye ayrı:**
  - Görevli bir tebrik görseli hazırlar: yapay zekâya birkaç seçenek ürettirip birini seçer ya da hazır
    bir tasarımı yükler.
  - Sistem her alıcı için bu görselin üzerine adını, partinin yazı tipi ve renkleriyle kendisi yazar.
- **Video:** Kısa bir tebrik videosunun üzerine isim yazdırılır. Video kaynağını görevli yükler.
- Gönderim mevcut kampanya sistemiyle, görsel başlıklı onaylı bir şablonla yapılır. **Ekleme:** Bugün bir
  kampanyanın bütün alıcılarına aynı başlık görseli gidiyor (`campaigns.py`, `media_overrides`). Alıcı
  başına üretilen görselin kullanılabilmesi gerekir.
- Görevli göndermeden önce birkaç örnek alıcı için sonucu önizler; isim taşması ve yazım kontrol edilir.

### 5.4 Fırsat ve olay bildirimleri (kullanıcıyla kararlaştırıldı)

1. **Kaynaklar:**
   - belediye duyuruları (Bakırköy, İBB)
   - haber siteleri (RSS)
   - burs, iş ve kurs için resmî kaynaklar (İŞKUR, KYK, İSMEK gibi)

   Kaynak listesi panelden yönetilir.
2. Sistem kaynakları **günde bir** tarar. Yapay zekâ her haber için şunları değerlendirir:
   - Bakırköy'ü ilgilendiriyor mu?
   - Hedef kitle kim: öğrenci, iş arayan, emekli, esnaf, aile, genel?
   - Son başvuru tarihi var mı?

   Sonra kendi cümleleriyle kısa bir özet yazar ve kaynağın bağlantısını ekler. Haber metni kopyalanmaz.
3. Görevli panelde **önerilenler** listesini görür ve uygun olanları onaylar. Yapay zekâ kendi başına
   göndermez.
4. Onaylanan madde yalnızca **eşleşen ve izin vermiş** vatandaşlara gider. Kişi başı sıklık sınırı
   haftada en fazla 2 bildirimdir; ayarlanabilir.
5. **Vatandaş profili:**
   - İlk yazışmada bot 2-3 kısa soru sorar: mahalle, durum (öğrenci / çalışan / iş arıyor / emekli /
     diğer) ve ilgi alanları.
   - Ardından açıkça bildirim izni ister.
   - Cevaplar üye kaydına yazılır. Vatandaş "durdur" yazarak her zaman çıkabilir; bu akış zaten var.

### 5.5 Bakırköy numarası ve bölge

- Numara `docs/meta-kurulum.md` adımlarıyla panele bağlanır. Meta işletme hesabı şube adına açılır.
- **Ekleme:** Bugün numaraya ilk kez yazan biri bölgesi boş bir üye olarak oluşturuluyor
  (`webhook.py`, `_find_or_create_member`). Bu yüzden Bakırköy ilçe yöneticisi onu göremez. Numaraya
  ait **varsayılan il ve ilçe** ayarlanabilmeli: yeni kişi ve konuşması İstanbul/Bakırköy'e düşmeli.
- Mahalle verisi yok. Üyeye **mahalle** alanı eklenir; Bakırköy'ün mahalle listesi seed verisine girer.

### 5.6 Tasarımı yazanın kararları (kullanıcı okurken kontrol etmeli)

- **Görevli kim?** Şikâyetleri Bakırköy ilçe yöneticisi ve gelen kutusu yetkisi olan kullanıcılar görür.
  Gönüllüler yalnızca kendilerine atanan şikâyetleri görür; mevcut bölge ve rol kuralları aynen geçerlidir.
  Mercie e-posta gönderme yetkisi ilçe yöneticisi ve üstündedir.
- **Bot olduğu söylenir.** İlk cevapta vatandaşa bir yapay zekâ asistanıyla konuştuğu ve istediğinde bir
  görevliye aktarılabileceği söylenir.
- **Konu dışı mesajlar:**
  - Genel siyaset tartışması, hakaret ya da şube dışı konularda yapay zekâ kendi başına cevap üretmez,
    görevliye aktarır.
  - Yapay zekâ söz vermez: "çözeceğiz" demez, "ilettik, takip ediyoruz" der.
- **Başlangıç kategorileri:** yol ve kaldırım, temizlik ve çöp, park ve yeşil alan, su ve kanalizasyon,
  elektrik ve aydınlatma, ulaşım, gürültü, güvenlik, sosyal yardım, diğer. Panelden düzenlenebilir.
- **Ad bilgisi:** Kişiye özel görselde WhatsApp profil adı (takma ad olabilir) yerine vatandaşın profil
  sorularında verdiği ad kullanılır. Ad yoksa görselde isimsiz bir tebrik metni kullanılır.
- **Yapay zekâ harcama sınırı:** varsayılan aylık 50 dolar. Sınıra yaklaşınca merkez yöneticisine
  uyarı gider. Sınır aşılırsa yeni şikâyetler yapay zekâsız olarak görevliye düşer.

## 6. Uygulayıcıya bırakılanlar

Bunlar uygulayıcının vereceği kararlardır; gerekçeli seçim yeterli:

- Yapay zekâ çağrılarının **arka planda** yapılması. Webhook Meta'ya hemen cevap dönmeli; mevcut Celery
  yapısı kullanılır. Metin modeli: Claude (`claude-sonnet-5-5`); haber ayıklama gibi toplu ve ucuz işler
  için `claude-haiku-5-5` düşünülebilir.
- Görsel üretim servisinin seçimi (Claude görsel üretmez), sağlayıcı katmanının arkasında.
- Kişisel bilgi ayıklama yöntemi: telefon, TC kimlik, e-posta ve ad soyad yapay zekâya gitmeden maskelenir.
- Bu işin mevcut karar ağacı motoruyla birleşme biçimi. Anahtar kelimeyle başlayan akışlar (örn.
  `durdur`, `merhaba`) önce çalışmalı; hiçbir akışa uymayan serbest mesajlar şikâyet asistanına
  gitmeli.
- Yeni şablonlar: şikâyet durumu, fırsat bildirimi, görselli tebrik. Bunların Meta onayı için örnek
  metinleri hazırlanmalı.
- İsim yazdırma ve video işleme kütüphaneleri (örn. Pillow, ffmpeg).
- Yapay zekâ harcaması için aylık üst sınır ve sistem sağlığı sayfasında görünürlük.
- Testler: yapay zekâ ve SMTP çağrıları sahte (mock) servislerle test edilir; mevcut WhatsApp mock modu
  gibi.

## 7. Önerilen sıra

Her biri ayrı ayrı kullanılabilir olacak şekilde:

1. **Bakırköy numarasını bağlama ve bölge düzeltmesi** (5.5). Ayrıca dün beklemede kalan gerçek Meta testi.
2. **Şikâyet asistanı, şikâyet kayıtları, mercii rehberi ve e-posta** (5.1, 5.2). Müşterinin en çok
   istediği kısım.
3. **Vatandaş profili ve fırsat bildirimleri** (5.4).
4. **Kişiye özel görsel ve video** (5.3). İlk bayramdan önce yetişmeli.
