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

## Sonraki fazlarda eklenecekler

- Üye detayı görüntüleme, dışa aktarma ve toplu gönderim için `member.view`, `member.export`, `campaign.send` denetim kayıtları (Faz 2–3)
- Unutulma hakkı: üye + mesaj içeriklerinin anonimleştirilmesi, `kvkk.erase` kaydı (Faz 2)
- Gönderim anında `SKIPPED_NO_CONSENT` kapısı (Faz 3)

## Altyapı / hukuk ekibinin sorumluluğunda

- VERBİS kaydı ve aydınlatma metinleri
- Disk ve yedek şifrelemesi, yedeklerin saklama süresi
- Veri saklama ve imha politikası (ör. denetim kayıtları için saklama süresi)
- Yurt dışına aktarım değerlendirmesi: WhatsApp Cloud API mesajları Meta altyapısından geçer
- Meta'nın WhatsApp Business politikasının siyasi kuruluşlar için güncel durumunun yazılı teyidi
