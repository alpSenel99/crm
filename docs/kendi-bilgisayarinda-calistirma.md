# Kendi bilgisayarınızda çalıştırma

Bu kılavuz paneli **denemek ya da tanıtmak** için kendi Windows bilgisayarınızda nasıl açacağınızı anlatır.
Panel bu kurulumda test modunda çalışır:

- İçinde örnek üyeler, şablonlar ve hazır karar ağaçları vardır.
- WhatsApp'a gerçek mesaj gitmez. Üye gibi mesaj yazmak için paneldeki **WhatsApp simülatörü** kullanılır.

> **Gerçek üye verisini bu kuruluma yüklemeyin.** İçindeki anahtarlar herkese açık örnek değerlerdir,
> yedek alınmaz ve bilgisayar kapanınca panel de kapanır. Gerçek kullanım için
> [canliya-gecis.md](canliya-gecis.md) kılavuzuna bakın.

Kurulum yaklaşık 20-30 dakika sürer; çoğu indirme beklemesidir.

## Gerekenler

- Windows 10 ya da 11
- En az 8 GB bellek (16 GB rahat eder) ve 20 GB boş disk
- İnternet bağlantısı

## 1. Docker Desktop'ı kurun

Docker, paneli oluşturan parçaları (veritabanı, sunucu, ekran) bilgisayarınıza tek seferde kurup çalıştıran
programdır.

1. <https://www.docker.com/products/docker-desktop/> adresinden **Windows** sürümünü indirip kurun.
2. Kurulum isterse bilgisayarı yeniden başlatın.
3. Docker Desktop'ı açın. Kullanım koşullarını kabul edin; hesap açmanız gerekmez, "Skip" diyebilirsiniz.
4. Pencerenin sol altında **Engine running** yazısını görene kadar bekleyin.

Docker "WSL güncellemesi gerekli" derse, ekrandaki düğmeye basın ya da PowerShell'de `wsl --update`
komutunu çalıştırıp Docker'ı yeniden açın.

## 2. Programı indirin

1. Bu GitHub sayfasında yeşil **Code** düğmesine, ardından **Download ZIP**'e basın.
2. İnen ZIP dosyasına sağ tıklayıp **Tümünü ayıkla** deyin ve Masaüstüne çıkarın. Klasörün adı `crm-main` olur.

Git kullanıyorsanız ZIP yerine şu komut da olur: `git clone https://github.com/alpSenel99/crm.git`

## 3. Paneli başlatın

1. `crm-main` klasörünü açın.
2. Klasörde boş bir yere **Shift tuşuna basılı tutarak sağ tıklayın** ve **"PowerShell penceresini burada aç"**
   ya da **"Terminalde aç"** seçeneğini seçin.
3. Açılan pencereye aşağıdaki komutları **sırayla** yazın ve her birinden sonra Enter'a basın.

Ayar dosyasını oluşturun (yalnızca ilk sefer):

```powershell
Copy-Item .env.example .env
```

Paneli kurup başlatın. İlk seferde 10-15 dakika sürer:

```powershell
docker compose up -d --build
```

Giriş bilgilerini görün:

```powershell
docker compose logs migrate
```

Çıktıda **"YENİ OLUŞTURULAN KULLANICILAR"** başlığının altında e-postalar ve parolalar yazar. Parolalar
**yalnızca bu ilk kurulumda bir kez** gösterilir; bir yere not edin.

## 4. Paneli açın

Tarayıcınızda şu adrese girin: **<http://localhost:3000>**

Deneyebileceğiniz hesaplar:

| Hesap | Ne görür? |
| --- | --- |
| `admin@example.org` | Genel merkez yöneticisi: her şey |
| `il.istanbul@example.org` | Sadece İstanbul |
| `ilce.kadikoy@example.org` | Sadece Kadıköy |
| `gonullu.kadikoy@example.org` | Sadece kendisine atanan konuşmalar |

Yetkilerin farkını görmek için aynı işleme farklı hesaplarla bakın.

Kısa bir deneme turu:

1. **Üyeler** sayfasında örnek üyelere bakın.
2. **WhatsApp simülatörü** sayfasında bir üye seçip `merhaba` yazın. Karar ağacı size sorular sorar;
   düğmelere basarak cevap verin. `durdur` yazarsanız üye bilgilendirme mesajlarından çıkar.
3. **Kampanyalar → Yeni kampanya** ile bir duyuru hazırlayıp gönderin. Mesajlar simülatöre düşer,
   rapor kampanya sayfasında görünür.
4. **Gelen kutusu**'nda üyelerden gelen mesajları cevaplayın.

## Sonraki kullanımlar

Docker Desktop'ı açın, `crm-main` klasöründe PowerShell açıp şunu yazın:

```powershell
docker compose up -d
```

Yarım dakika sonra <http://localhost:3000> açılır. Verileriniz kaybolmaz.

Paneli kapatmak için:

```powershell
docker compose stop
```

## Sorun çıkarsa

| Sorun | Çözüm |
| --- | --- |
| `docker` komutu bulunamadı | Docker Desktop kurulu ve açık mı? Kurduktan sonra PowerShell penceresini kapatıp yeniden açın. |
| "port is already allocated" hatası | Bilgisayarınızda 3000, 8000, 5432 ya da 6379 portunu kullanan başka bir program var (çoğunlukla kurulu bir PostgreSQL). O programı kapatın. Sadece 3000 doluysa `.env` dosyasına `PANEL_PORT=3001` satırını ekleyip paneli <http://localhost:3001> adresinden açın. |
| Sayfa açılıyor ama giriş yapılamıyor | Arka plan servisleri henüz kalkmamış olabilir. Bir dakika bekleyin ya da `docker compose up -d` komutunu tekrar çalıştırın. |
| Parolaları not etmeyi unuttum | Her şeyi sıfırdan kurun: `docker compose down -v`, ardından `docker compose up -d --build`. **Bu, paneldeki bütün verileri siler.** |
| Bir şey çalışmıyor, neden bilmiyorum | `docker compose ps` ile hangi parçanın durduğuna, `docker compose logs backend` ile hata mesajına bakın. |

## Tamamen kaldırma

Paneli ve bütün verilerini silmek için klasörde şunu çalıştırın, sonra `crm-main` klasörünü silin:

```powershell
docker compose down -v --rmi local
```
