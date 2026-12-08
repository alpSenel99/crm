# KVKK — Teknik ve İdari Tedbirler Notları

> Bu doküman hukuki görüş değildir; teknik ekibin uyguladığı tedbirleri ve hukuk/altyapı ekibine bırakılan konuları listeler.

## Veri sınıfı

Siyasi parti üyeliği ve siyasi görüşe ilişkin veriler KVKK m.6 kapsamında **özel nitelikli kişisel veri** sayılır. İşleme için açık rıza veya kanunda öngörülen bir hukuki sebep ile Kurul'un belirlediği yeterli önlemler gerekir.

## Uygulamada alınan teknik tedbirler (Faz 1)

| Tedbir | Nerede |
|---|---|
| Rıza ispat günlüğü (append-only) | `consent_events` tablosu + DB trigger'ı |
| Denetim kaydı (append-only, UPDATE/DELETE/TRUNCATE engelli) | `audit_logs` tablosu + `forbid_mutation()` trigger'ı |
| Bölge bazlı erişim kısıtı (en az yetki) | `app/rbac/scoping.py` |
| Kapsam dışı kayıtlar için 404 (varlık sızdırmama) | `app/api/v1/users.py` |
| Parolalar Argon2id ile | `app/core/security.py` |
| TOTP 2FA, gizli anahtar Fernet ile şifreli | `app/core/totp.py`, `users.totp_secret_enc` |
| Hesap kilitleme (5 hatalı deneme / 15 dk) | `app/api/v1/auth.py` |
| Rol/bölge değişiminde tüm oturumların iptali | `app/api/v1/users.py`, `app/api/deps.py` |
| Loglarda ve denetim kayıtlarında telefon maskeleme | `app/core/logging.py`, `app/services/audit.py` |
| Anonimleştirmeye hazır şema (phone NULL olabilir, `anonymized_at`) | `members` tablosu |
| Varsayılan rıza durumu: **rızasız** (`opt_in_status=false`) | `members` tablosu |

## Faz 2'de eklenenler

| Tedbir | Yer |
|---|---|
| `member.view`, `member.export` (adet + filtreler), `member.import`, `kvkk.export`, `kvkk.erase`, `message.send_template` denetim kayıtları | `app/api/v1/members.py`, `members_io.py`, `messages.py` |
| Gönüllüler telefonu maskeli görür; üyelik numarası gizlenir | `app/api/v1/members.py` (`present`) |
| Şablon gönderimi rızasız üyeye **409 NO_CONSENT** ile reddedilir (kampanya kapısına ek savunma) | `app/services/messaging.py` |
| Bize yazan yeni numara rızasız aday olarak açılır; yazmak rıza sayılmaz | `app/services/webhook.py` |
| İçe aktarmada rıza: kaynağı (`import`, iş no, satır, dosya adı) değişmez kayıt olarak tutulur. Rızasını geri almış kişi içe aktarma ile **yeniden opt-in yapılamaz**; "hayır" yazan dosya mevcut rızayı silmez | `app/services/member_io.py` |
| Dışa aktarmada CSV/Excel formül enjeksiyonu koruması | `app/services/member_io.py` (`_safe_cell`) |
| Erişim hakkı (md. 11): üyenin tüm verisinin JSON dökümü | `GET /members/{id}/kvkk-export` |
| Unutulma hakkı: kimlik bilgileri, mesaj içerikleri, iç notlar ve gönüllü başvurusu anonimleştirilir; rıza geçmişi ispat için kalır | `POST /members/{id}/anonymize` |
| Webhook: HMAC-SHA256 imza doğrulaması, aynı gövdenin tekrar işlenmemesi | `app/api/v1/webhooks.py` |

## Sonraki fazlarda eklenecekler

- Kampanya gönderiminde alıcı bazında `SKIPPED_NO_CONSENT` kapısı ve `campaign.send` kaydı (Faz 3)
- "DURDUR" yanıtıyla otomatik opt-out (Faz 3 karar ağacı)

## Altyapı / hukuk ekibinin sorumluluğunda

- VERBİS kaydı ve aydınlatma metinleri
- Disk ve yedek şifrelemesi, yedeklerin saklama süresi
- Veri saklama ve imha politikası (ör. denetim kayıtları için saklama süresi)
- Yurt dışına aktarım değerlendirmesi: WhatsApp Cloud API mesajları Meta altyapısından geçer
- Meta'nın WhatsApp Business politikasının siyasi kuruluşlar için güncel durumunun yazılı teyidi
