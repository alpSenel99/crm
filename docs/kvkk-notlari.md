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

## Faz 3'te eklenenler

| Tedbir | Yer |
|---|---|
| Kampanyada rıza kapısı iki kez uygulanır: başlatırken rızasızlar `SKIPPED_NO_CONSENT` olarak yazılır, her mesajdan hemen önce de yeniden kontrol edilir (başlatmadan sonra DURDUR diyen kişiye gönderilmez) | `app/services/campaigns.py` |
| `campaign.send` (hedef kitle sayıları ile), `campaign.pause/resume/cancel`, `flow.publish`, `conversation.assign` denetim kayıtları | `app/api/v1/campaigns.py`, `flows.py`, `inbox.py` |
| DURDUR / İPTAL / STOP veya "Bilgilendirme Durdur" butonu rızayı **her durumda** geri alır (konuşma temsilcideyken ya da başka bir akış yanıt beklerken de). Kanıt olarak mesaj kimliği saklanır | `global_opt_out` sistem akışı, `app/flows/engine.py` |
| Yeniden rıza yalnızca kişinin kendi "BAŞLAT" mesajıyla verilir (kaynak `whatsapp`, mesaj kimliği kanıt) | `global_opt_in` sistem akışı |
| Sistem akışları kapatılamaz ve silinemez | `app/api/v1/flows.py` |
| Akış oturumlarındaki yanıtlar bölge kapsamına göre gösterilir; gönüllüler gelen kutusunda telefonu maskeli görür | `app/api/v1/flows.py`, `inbox.py` |

## Faz 4'te eklenenler

| Tedbir | Yer |
|---|---|
| Erişim belirteci tarayıcıda yalnızca bellekte tutulur; yenileme çerezi httpOnly'dir ve panel ile API aynı kökenden sunulur | `frontend/src/lib/api.ts`, `next.config.ts` |
| İki adımlı doğrulaması olmayan yöneticiler, kurulum bitene kadar yalnızca hesap sayfasını açabilir | `frontend/src/components/shell/panel-shell.tsx`, `/hesap` |
| KVKK ekranı: veri dökümü ve anonimleştirme. Anonimleştirme gerekçe ister ve üyenin adının yazılmasıyla onaylanır; yetki yalnızca genel merkezdedir | `/kvkk`, `components/members/kvkk-actions.tsx` |
| Denetim kaydı ekranı salt okunurdur. Önce/sonra değerleri, IP ve işlemi yapan kişi bölge kapsamına göre gösterilir | `/denetim`, `app/api/v1/audit_logs.py` |
| Panelde rıza durumu her listede metin ve işaretle gösterilir; kampanya başlatmadan önce rızasız kişi sayısı ayrıca belirtilir | `ConsentMark`, kampanya hazırlık kontrolleri |
| Panel imajı root olmayan kullanıcıyla çalışır ve gizli anahtar içermez (backend adresi derleme argümanıdır) | `frontend/Dockerfile` |

## Şikâyet asistanı ve mercie e-posta

| Tedbir | Yer |
|---|---|
| Vatandaş mesajları yapay zekâ ile işlenir (şikâyeti anlama, kategori, kısa özet, cevap taslağı). Yapay zekâya vatandaşın adı ve telefonu gönderilmez; metindeki ad, telefon, e-posta, T.C. kimlik no ve IBAN maskelenir. Yapay zekâ hata verirse kaydedilen özet de maskelenir | `app/ai/redact.py`, `app/services/assistant.py` |
| Gerçek WhatsApp hattında sahte (mock) yapay zekâyla uygulama açılmaz; aylık harcama sınırı vardır | `app/core/config.py`, `app/ai/usage.py` |
| Mercie giden e-postada vatandaşın kimliği varsayılan olarak yer almaz. Ad ve telefon ancak görevli ekleyip vatandaşın iznini teyit ederse eklenir; bu seçim ve teyit denetim kaydına yazılır | `app/services/complaints.py`, `app/api/v1/complaints.py` |
| Unutulma hakkı şikâyetleri de kapsar: özet, konum, mahalle, cevap ve e-posta taslakları silinir (kategori, durum, tarihler istatistik için kalır). Yalnızca bu kişiye ait gelen fotoğraf/videolar veritabanından ve diskten silinir | `app/services/members.py` (`anonymize`) |
| KVKK veri dökümü şikâyetleri (kategori, durum, tarihler, özet, mahalle, konum) ve kanıt dosyası sayısını içerir | `app/services/members.py` (`kvkk_export`) |

**Hukuk onayı gerekir:** Yapay zekâ sağlayıcısı (Anthropic) yurt dışındadır; maskelenmiş mesaj metni yurt
dışına aktarılır. Aydınlatma metni bu işlemeyi ve aktarımı içerecek şekilde güncellenip hukuk biriminden onay
alınmadan asistan gerçek hatta açılmamalıdır. Vatandaşa ilk mesajda yapay zekâ destekli asistanla yazıştığı
ve istediği an "görevli" yazabileceği söylenir.

## Altyapı / hukuk ekibinin sorumluluğunda

- VERBİS kaydı ve aydınlatma metinleri
- Disk ve yedek şifrelemesi, yedeklerin saklama süresi
- Veri saklama ve imha politikası (ör. denetim kayıtları için saklama süresi)
- Yurt dışına aktarım değerlendirmesi: WhatsApp Cloud API mesajları Meta altyapısından geçer; şikâyet
  asistanının maskelenmiş metinleri yapay zekâ sağlayıcısına (Anthropic) gider
- Meta'nın WhatsApp Business politikasının siyasi kuruluşlar için güncel durumunun yazılı teyidi
