# Parti CRM — WhatsApp Üye Yönetimi, Duyuru ve Karar Ağacı Platformu

Resmî **Meta WhatsApp Cloud API (v23.0)** tabanlı, self-hosted, Türkçe arayüzlü ve KVKK odaklı üye yönetim platformu.

> Durum: **Faz 1 tamamlandı** (iskelet, şema, RBAC, kimlik doğrulama, denetim kaydı, seed).
> Mimari plan: [docs/faz-1-mimari-plan.md](docs/faz-1-mimari-plan.md) · KVKK notları: [docs/kvkk-notlari.md](docs/kvkk-notlari.md)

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
3. API'yi (`http://localhost:8000`), Celery worker ve beat servislerini başlatır.

İlk çalıştırmada oluşturulan kullanıcıların parolaları **yalnızca bir kez** `migrate` loguna yazılır:

```powershell
docker compose logs migrate
```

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

## Proje yapısı

```
backend/
  app/
    core/       ayarlar, güvenlik (Argon2id, JWT), TOTP, şifreleme, loglama
    db/         SQLAlchemy taban sınıfları ve oturum
    models/     24 tablo (bölge, kullanıcı, üye, şablon, kampanya, gelen kutusu, karar ağacı, denetim)
    rbac/       rol→izin matrisi ve bölge kapsamı (scope_query)
    services/   audit, auth, kullanıcı kuralları
    api/v1/     auth, users, regions, audit-logs
    seed/       81 il / 973 ilçe, 9 şablon, 3 karar ağacı, demo veriler
    workers/    Celery (Faz 3'te kampanya görevleri)
  alembic/      migration'lar
  tests/
frontend/       Faz 4 (Next.js)
```

## Yol haritası

- **Faz 2:** Meta Cloud API istemcisi, mock/simülatör modu, imza doğrulamalı webhook, Üye CRM + CSV içe aktarma
- **Faz 3:** Celery kampanya kuyruğu (KVKK opt-in kapısı), karar ağacı motoru, ortak gelen kutusu API'leri
- **Faz 4:** Next.js yönetim paneli
