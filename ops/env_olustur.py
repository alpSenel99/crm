"""Canlı ortam için .env.production dosyasını güçlü, rastgele anahtarlarla oluşturur.

Kullanım (sunucuda, proje klasöründe; yalnızca Python 3 standart kütüphanesi gerekir):
    python ops/env_olustur.py --alan-adi panel.ornek.org --eposta it@ornek.org

Üretilen dosya gizlidir: GitHub'a gönderilmez (.gitignore), kimseyle paylaşılmaz. İçindeki
FIELD_ENCRYPTION_KEY ve BACKUP_PASSPHRASE kaybolursa şifreli veriler ve yedekler açılamaz; dosyanın
bir kopyasını parola yöneticisinde ya da kasada saklayın.
"""

from __future__ import annotations

import argparse
import base64
import os
import re
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def build(domain: str, email: str) -> str:
    pg_password = secrets.token_urlsafe(32)
    values = {
        "domain": domain,
        "email": email,
        "secret_key": secrets.token_urlsafe(48),
        "fernet_key": base64.urlsafe_b64encode(os.urandom(32)).decode(),
        "pg_password": pg_password,
        "backup_passphrase": secrets.token_urlsafe(32),
    }
    return """\
# =====================================================================
# CANLI ORTAM AYARLARI. GİZLİDİR: paylaşmayın, GitHub'a göndermeyin.
# ops/env_olustur.py ile üretildi. Bir kopyasını güvenli bir yerde saklayın.
# =====================================================================
APP_ENV=production

# Panelin adresi ve HTTPS sertifikası (Let's Encrypt) için iletişim e-postası
DOMAIN={domain}
ACME_EMAIL={email}
CORS_ORIGINS=https://{domain}

SECRET_KEY={secret_key}
# Bu anahtar kaybolursa iki adımlı doğrulama kayıtları açılamaz
FIELD_ENCRYPTION_KEY={fernet_key}

POSTGRES_USER=crm
POSTGRES_PASSWORD={pg_password}
POSTGRES_DB=crm
DATABASE_URL=postgresql+asyncpg://crm:{pg_password}@postgres:5432/crm
REDIS_URL=redis://redis:6379/0

ACCESS_TOKEN_TTL_MIN=15
REFRESH_TOKEN_TTL_DAYS=7
LOGIN_MAX_FAILED=5
LOGIN_LOCK_MINUTES=15
# Merkez yöneticileri iki adımlı doğrulama kurmadan panele giremez
REQUIRE_2FA_FOR_SUPER_ADMIN=true

# --- WhatsApp Cloud API: docs/meta-kurulum.md ---
# Meta hesabı hazır olana kadar true kalabilir; gerçek üyelere yazmak için false yapın.
WHATSAPP_MOCK_MODE=true
WHATSAPP_API_VERSION=v23.0
WHATSAPP_PHONE_NUMBER_ID=
WHATSAPP_BUSINESS_ACCOUNT_ID=
WHATSAPP_ACCESS_TOKEN=
WHATSAPP_APP_SECRET=
WHATSAPP_VERIFY_TOKEN={verify_token}
WHATSAPP_APP_ID=
# Bölgesi bilinmeyen kişilerin yazdığında düşeceği bölge ("İl/İlçe"); boş bırakılırsa kapalı
WHATSAPP_DEFAULT_DISTRICT=İstanbul/Bakırköy

# --- Şikâyet asistanı (yapay zekâ): docs/canliya-gecis.md ---
# Gerçek WhatsApp hattında (WHATSAPP_MOCK_MODE=false) sahte yapay zekâ ile uygulama açılmaz.
AI_PROVIDER=anthropic
# Anthropic konsolundan alınan anahtarı buraya yazın. Hat mock iken boş kalabilir; gerçek hatta geçmeden
# doldurulmalıdır (boşsa uygulama açılmaz).
ANTHROPIC_API_KEY=
# Aylık yapay zekâ harcama sınırı (ABD doları); aşılınca asistan sabit "aldık" mesajına döner
AI_MONTHLY_BUDGET_USD=50
# İlk hafta false: asistanın her cevabı taslak olarak bekler, görevli onaylayıp gönderir.
# Cevaplar bir hafta boyunca kontrol edildikten sonra true yapılabilir.
ASSISTANT_AUTO_REPLY=false

# --- E-posta (şikâyeti mercie iletme): docs/canliya-gecis.md ---
# SMTP_HOST boşken gerçek hatta şikâyet iletilemez (panel hata verir). Kurumsal e-posta sağlayıcınızın
# SMTP bilgilerini yazın; 587 için SMTP_STARTTLS=true, 465 için false.
SMTP_HOST=
SMTP_PORT=587
SMTP_USER=
SMTP_PASSWORD=
SMTP_FROM=
SMTP_STARTTLS=true

# --- İlk kurulum ---
# İlk merkez yöneticisi. Parola boşsa rastgele üretilir ve "migrate" servis loguna bir kez yazılır:
#   docker compose --env-file .env.production -f docker-compose.prod.yml logs migrate
# İlk girişte parolayı değiştirin ve iki adımlı doğrulamayı kurun.
SEED_ADMIN_EMAIL={email}
SEED_ADMIN_PASSWORD=
SEED_DEMO_DATA=false

# --- Yedekleme: docs/canliya-gecis.md ---
# Yedekler ./backups klasörüne bu parolayla AES-256 şifreli yazılır. Parola kaybolursa yedek açılamaz.
BACKUP_PASSPHRASE={backup_passphrase}
BACKUP_KEEP_DAYS=14
BACKUP_INTERVAL_HOURS=24

# --- İzleme (isteğe bağlı) ---
# Sentry ya da kendi sunucunuzda GlitchTip proje adresi. Boşsa hatalar yalnızca loglara ve
# merkez yöneticilerine panel bildirimi olarak düşer. Kişisel veri gönderilmez.
SENTRY_DSN=
""".format(**values, verify_token=secrets.token_urlsafe(24))


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description="Canlı ortam .env.production dosyası üretir.")
    p.add_argument("--alan-adi", required=True, help="Panelin alan adı, örn. panel.ornek.org")
    p.add_argument("--eposta", required=True, help="Sertifika bildirimleri ve ilk yönetici e-postası")
    p.add_argument("--cikti", default=str(ROOT / ".env.production"))
    p.add_argument("--uzerine-yaz", action="store_true", help="Var olan dosyanın üzerine yaz (eski anahtarlar kaybolur!)")
    a = p.parse_args()

    domain = a.alan_adi.strip().lower().removeprefix("https://").removeprefix("http://").strip("/")
    if not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", domain):
        print(f"Geçersiz alan adı: {a.alan_adi}", file=sys.stderr)
        return 2
    if "@" not in a.eposta:
        print(f"Geçersiz e-posta: {a.eposta}", file=sys.stderr)
        return 2
    out = Path(a.cikti)
    if out.exists() and not a.uzerine_yaz:
        print(f"{out} zaten var. Mevcut anahtarlarla şifrelenmiş veriler bozulmasın diye üzerine yazılmadı.", file=sys.stderr)
        return 1
    out.write_text(build(domain, a.eposta.strip()), encoding="utf-8", newline="\n")
    try:
        os.chmod(out, 0o600)
    except OSError:
        pass
    print(f"Oluşturuldu: {out}")
    print("Anahtarlar ekrana yazılmadı. Dosyanın bir kopyasını güvenli bir yerde saklayın.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
