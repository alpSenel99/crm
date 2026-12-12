# Yapay zekâ bağlantısı sayfası — kısa tasarım

**Amaç:** Şubedeki görevli, geliştiriciye sormadan Claude'u panele bağlayabilsin. WhatsApp bağlantısı sayfası da aynı sade dille yeniden yazılır.

**Kim görür:** Yalnızca `system:read` yetkisi olanlar (genel merkez yöneticisi), WhatsApp sayfası gibi.

## Sayfa (/yapay-zeka-baglantisi)
1. Claude hesabı aç ve anahtar al — anahtar girilmişse ✓. "Bu ne demek?" açıklaması: abonelikten ayrı, kullandıkça ödenen API hesabı; mesaj başına yaklaşık 1 sent; console.anthropic.com adımları.
2. Anahtarı .env dosyasına yaz ve sistemi yeniden başlat — gerçek yapay zekâ devredeyse ✓. Değişken listesi (değerler hiç gösterilmez), kopyalanabilir satırlar ve yeniden başlatma komutu.
3. Bağlantıyı dene — düğmeyle; Claude'a çok kısa bir istek gider, harcamaya yazılır. Otomatik çalışmaz (para harcamasın diye).
- Durum bölümü: bu ayın harcaması / aylık sınır çubuğu; otomatik cevabın açık/kapalı olduğu ve ne anlama geldiği.

## Arka uç
- `GET /api/v1/system/ai-status`: sağlayıcı ayarı, anahtar girildi mi (değer asla), fiilen kullanılan sağlayıcı (mock/anthropic), model, ay harcaması, aylık sınır, otomatik cevap, gerçek hat mı.
- `POST /api/v1/system/ai-test`: sahte sağlayıcıdaysa denemeden "gerçek bağlantı yok" döner; sınır dolmuşsa çağırmaz; gerçekse küçük bir JSON isteği atar, kullanımı kaydeder, denetim kaydına yazar, `{ok, message}` döner.

## Kurallar
- Anahtar panelden girilmez ve hiçbir cevapta yer almaz; yalnızca `.env`.
- Teknik terimler ya hiç kullanılmaz ya da yanında açıklaması olur.

## Kapsam dışı
- SMTP (e-posta) bağlantı sayfası — ileride aynı tarzda eklenebilir.

## Yaklaşımlar
- Seçilen: WhatsApp sayfasının adım bileşenlerini ortak dosyaya alıp iki sayfada kullanmak; durum için ayrı uç nokta.
- Elenen: Sistem sağlığı sayfasına ekleme (adım adım kurulum oraya sığmaz); anahtarı panelden girme (güvenlik kuralına aykırı).
