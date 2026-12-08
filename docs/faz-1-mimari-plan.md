# Faz 1 — Mimari Plan, Veritabanı Şeması ve Klasör Yapısı

> Durum: **ONAY BEKLİYOR** · Tarih: 2026-12-08
> Kapsam: Proje iskeleti, Docker Compose (PostgreSQL + Redis), tüm veritabanı şeması (SQLAlchemy + Alembic), RBAC + JWT + TOTP altyapısı, Audit Log, seed script'i.
> Faz 1'de kodlanmayacaklar: Meta istemcisi, webhook, CSV import, Celery görevleri, karar ağacı motoru, frontend (Faz 2–4).

---

## 0. Başlamadan önce: iki kritik risk

### 0.1 Meta WhatsApp Business politikası ve siyasi partiler
Meta'nın **WhatsApp Business Messaging Policy** metni, siyasi partilerin, politikacıların, adayların ve siyasi kampanyaların WhatsApp Business Platform'u kullanmasını tarihsel olarak kısıtlamıştır (bazı ülkelerde sınırlı istisnalar/pilot programlar dışında). Bu kısıt hâlâ geçerliyse WABA hesabı, numara veya şablonlar reddedilebilir ya da kapatılabilir.
**Öneri:** Gerçek numara bağlamadan önce politikanın güncel metnini ve Türkiye için bir istisna olup olmadığını Meta / resmî BSP üzerinden yazılı olarak teyit edin. Mock modu sayesinde geliştirme bu teyitten bağımsız ilerleyebilir; sistem mimarisi bu karardan etkilenmez.

### 0.2 KVKK: siyasi parti üyeliği "özel nitelikli kişisel veri"dir
KVKK m.6 kapsamında siyasi düşünceye ilişkin veri özel nitelikli sayılır. Bu, şemaya şu kararları yansıtır:
- Rıza ispatı için ayrı, değiştirilemez bir `consent_events` tablosu (sadece `opt_in_status` bayrağı yetmez).
- Kritik işlemlerin yanı sıra **üye detayı görüntüleme ve dışa aktarma** gibi erişimlerin de denetim kaydına alınması.
- `audit_logs` ve `consent_events` için DB seviyesinde UPDATE/DELETE engeli (trigger).
- TOTP gizli anahtarları uygulama seviyesinde şifreli (Fernet), parolalar Argon2id.
- Anonimleştirmede telefon `NULL` yapılır; mesaj içerikleri de temizlenir.
- Disk/yedek şifrelemesi ve VERBİS kaydı altyapı/hukuk tarafının sorumluluğundadır (dokümana not düşülecek).

---

## 1. Teknoloji Kararları

| Alan | Seçim | Not |
|---|---|---|
| Dil / Runtime | Python 3.12 | |
| Paket yöneticisi | **uv** (`pyproject.toml` + `uv.lock`) | Hızlı, Docker'da tekrar üretilebilir kurulum |
| Web | FastAPI + Uvicorn | `/api/v1` prefix'i |
| ORM | SQLAlchemy 2.x (async) + **asyncpg** | Typed `Mapped[]` modeller |
| Migration | Alembic (async env) | İlk migration tüm şemayı oluşturur |
| Doğrulama | Pydantic v2 + pydantic-settings | `.env` → `Settings` |
| DB | PostgreSQL 17 | Eklentiler: `pg_trgm`, `citext`, `pgcrypto` |
| Kuyruk | Redis 7 + Celery 5 | Faz 1'de sadece iskelet + `ping` görevi |
| Auth | PyJWT, argon2-cffi, pyotp, cryptography (Fernet) | |
| Telefon | `phonenumbers` (varsayılan bölge TR) | |
| Test | pytest + pytest-asyncio + httpx | Ayrı test veritabanı |
| Kalite | ruff + mypy | |

---

## 2. Klasör Yapısı

```
crm/
├── docker-compose.yml            # postgres, redis, backend, worker, beat (frontend Faz 4'te)
├── .env.example                  # Tüm değişkenler, gerçek değer YOK
├── .gitignore                    # .env, __pycache__, node_modules, media/
├── README.md                     # Kurulum: tek komut, Windows/PowerShell örnekleri
├── docs/
│   ├── faz-1-mimari-plan.md      # Bu doküman
│   └── kvkk-notlari.md           # Teknik/organizasyonel tedbirler listesi
├── backend/
│   ├── Dockerfile
│   ├── pyproject.toml / uv.lock
│   ├── alembic.ini
│   ├── alembic/
│   │   ├── env.py                # async engine
│   │   └── versions/0001_initial_schema.py
│   ├── app/
│   │   ├── main.py               # FastAPI app, router kayıtları, CORS, exception handler'lar
│   │   ├── core/
│   │   │   ├── config.py         # Settings (pydantic-settings)
│   │   │   ├── security.py       # Argon2id hash, JWT üret/doğrula, refresh rotasyonu
│   │   │   ├── totp.py           # pyotp + Fernet ile şifreli secret
│   │   │   ├── crypto.py         # Fernet yardımcıları
│   │   │   └── logging.py        # JSON log, PII maskeleme (telefon → 90555***2233)
│   │   ├── db/
│   │   │   ├── base.py           # DeclarativeBase, naming convention, mixin'ler
│   │   │   └── session.py        # async_sessionmaker, get_db dependency
│   │   ├── models/               # Her domain ayrı dosya (bkz. §3)
│   │   │   ├── __init__.py       # Alembic autogenerate için tüm modeller
│   │   │   ├── enums.py
│   │   │   ├── region.py  user.py  member.py  consent.py  segment.py
│   │   │   ├── event.py  media.py  template.py  campaign.py
│   │   │   ├── conversation.py  message.py  webhook.py
│   │   │   ├── flow.py  task.py  notification.py  audit.py  import_job.py
│   │   ├── schemas/              # Pydantic DTO'ları (auth, user, region, audit)
│   │   ├── rbac/
│   │   │   ├── roles.py          # Rol → izin kümesi matrisi
│   │   │   ├── permissions.py    # require_permission("member:export") dependency
│   │   │   └── scoping.py        # scope_query(stmt, Model, user) — TEK veri izolasyon noktası
│   │   ├── services/
│   │   │   ├── audit.py          # audit.log(actor, action, entity, before, after, request)
│   │   │   └── users.py          # Kullanıcı oluşturma kuralları (kim kimi oluşturabilir)
│   │   ├── api/
│   │   │   ├── deps.py           # current_user, db, request meta (IP, UA)
│   │   │   └── v1/
│   │   │       ├── router.py
│   │   │       ├── health.py     # /health (db + redis kontrolü)
│   │   │       ├── auth.py       # login, refresh, logout, me, 2fa/*
│   │   │       ├── users.py      # panel kullanıcıları CRUD (kapsamlı)
│   │   │       ├── regions.py    # il / ilçe listeleri
│   │   │       └── audit_logs.py # salt okunur, filtreli
│   │   ├── utils/
│   │   │   ├── phone.py          # normalize_phone()
│   │   │   └── turkish.py        # tr_lower(), tr_upper(), search_key()
│   │   ├── workers/
│   │   │   └── celery_app.py     # Faz 1: yapılandırma + ping görevi
│   │   └── seed/
│   │       ├── __main__.py       # python -m app.seed
│   │       ├── data/
│   │       │   ├── iller_ilceler.json   # 81 il, 973 ilçe
│   │       │   ├── templates.json       # 8 şablon + carousel
│   │       │   └── flows.json           # 3 karar ağacı
│   │       ├── regions.py  users.py  members.py  templates.py  flows.py  events.py
│   └── tests/
│       ├── conftest.py           # test DB, transaction rollback fixture'ı, kullanıcı fabrikaları
│       ├── test_migrations.py    # upgrade head → downgrade base → upgrade head
│       ├── test_phone.py
│       ├── test_turkish.py
│       ├── test_auth.py          # login, refresh rotasyonu, kilitleme, TOTP
│       ├── test_rbac_scoping.py  # rol × kaynak görünürlük matrisi
│       ├── test_audit.py         # kayıt düşüyor mu, UPDATE/DELETE engelli mi
│       └── test_seed.py          # iki kez çalıştırınca kopya oluşmuyor mu
└── frontend/                     # Faz 4 (Next.js) — Faz 1'de boş bırakılır
```

---

## 3. Veritabanı Şeması

Ortak kurallar:
- PK: `UUID` (`gen_random_uuid()`); il/ilçe için `SMALLINT`/`INT`, audit için `BIGSERIAL`.
- Zaman damgaları `TIMESTAMPTZ`, UTC saklanır; arayüz `Europe/Istanbul` gösterir.
- Bölgeye bağlı her tabloda `province_id` / `district_id` bulunur (veri izolasyonu filtreleri bu kolonlarla çalışır).
- Enum'lar PostgreSQL native enum.
- DB `UTF8`, sıralama için ICU collation `tr-TR-x-icu` (isim kolonlarında).

### 3.1 Bölge ve Kullanıcılar

**`provinces`** — 81 il
| Kolon | Tip | Not |
|---|---|---|
| id | SMALLINT PK | Plaka kodu (1–81) |
| name | TEXT UNIQUE | "İstanbul" |
| slug | TEXT UNIQUE | "istanbul" |

**`districts`** — 973 ilçe
| Kolon | Tip | Not |
|---|---|---|
| id | INT PK | |
| province_id | SMALLINT FK | |
| name | TEXT | UNIQUE(province_id, name) |

**`users`** — panel kullanıcıları (üyelerden ayrı)
| Kolon | Tip | Not |
|---|---|---|
| id | UUID PK | |
| email | CITEXT UNIQUE | |
| full_name | TEXT | |
| password_hash | TEXT | Argon2id |
| role | `user_role` | SUPER_ADMIN, PROVINCE_ADMIN, DISTRICT_ADMIN, VOLUNTEER |
| province_id | SMALLINT FK NULL | |
| district_id | INT FK NULL | |
| phone | TEXT NULL | NOTIFY_ADMIN bildirimleri için |
| is_active | BOOL | |
| totp_secret_enc | BYTEA NULL | Fernet ile şifreli |
| totp_enabled | BOOL | |
| failed_login_count / locked_until | INT / TIMESTAMPTZ | Brute-force koruması |
| last_login_at, created_at, updated_at | TIMESTAMPTZ | |

CHECK kısıtları: `PROVINCE_ADMIN ⇒ province_id NOT NULL`, `DISTRICT_ADMIN/VOLUNTEER ⇒ district_id NOT NULL` (ilçenin ili ile `province_id` tutarlılığı servis katmanında doğrulanır), `SUPER_ADMIN ⇒ ikisi de NULL`.

**`refresh_tokens`** — id, user_id FK, token_hash (SHA-256), family_id (yeniden kullanım tespitinde tüm aile iptal), expires_at, revoked_at, ip, user_agent.

### 3.2 Üye CRM

**`members`**
| Kolon | Tip | Not |
|---|---|---|
| id | UUID PK | |
| full_name | TEXT | |
| search_key | TEXT | `tr_lower(full_name)` — trigram GIN indeksli arama |
| phone | TEXT NULL | Sadece rakam, `905551112233`; **kısmi UNIQUE (phone IS NOT NULL)** — anonimleştirmede NULL olur |
| province_id / district_id | FK | |
| membership_status | `membership_status` | ACTIVE, PASSIVE, PROSPECT (aday / henüz üye olmayan WhatsApp kişisi) |
| membership_no | TEXT UNIQUE NULL | |
| membership_date | DATE NULL | |
| role_title | TEXT NULL | Görev |
| interests | TEXT[] | GIN indeks |
| tags | TEXT[] | GIN indeks |
| language | TEXT | default `tr` |
| opt_in_status | BOOL | default **false** |
| opt_in_timestamp / opt_out_timestamp | TIMESTAMPTZ NULL | |
| opt_in_source | TEXT NULL | import, whatsapp, form, manual |
| last_inbound_at | TIMESTAMPTZ NULL | 24 saatlik pencere hesabı |
| is_deleted / deleted_at / anonymized_at | BOOL / TIMESTAMPTZ | Soft delete + KVKK |
| created_by | UUID FK users NULL | |
| created_at / updated_at | TIMESTAMPTZ | |

İndeksler: (province_id, district_id), (opt_in_status) WHERE NOT is_deleted, GIN(tags), GIN(interests), GIN(search_key gin_trgm_ops).

> Etiketler için ayrı tablo yerine `TEXT[]` + GIN seçildi: segment sorguları (`tags && ARRAY[...]`, `@>`) hızlı ve basit kalır. Arayüzdeki öneri listesi `SELECT DISTINCT unnest(tags)` ile üretilir.

**`consent_events`** — rıza ispat günlüğü (append-only)
id, member_id FK, action (`OPT_IN` / `OPT_OUT`), source (import, whatsapp_button, whatsapp_keyword, panel, form), evidence JSONB (ör. wamid, buton payload'ı, import dosyası, işlemi yapan kullanıcı), created_at.

**`segments`** — id, name, description, filters JSONB (il, ilçe, etiket, ilgi alanı, görev, üyelik durumu, opt-in, etkinlik katılımı), province_id/district_id (oluşturanın kapsamı), created_by, created_at, updated_at.
`filters` bir JSON DSL'dir; Faz 2'de bu DSL'den SQLAlchemy sorgusu üreten tek bir derleyici yazılacak ve her zaman `scope_query` ile birleştirilecek.

**`events`** (etkinlikler) — id, name, province_id, district_id, starts_at, location, agenda, contact_person, created_by.
**`event_attendances`** — event_id, member_id (PK birlikte), status (`GOING`, `NOT_GOING`, `ATTENDED`), source (whatsapp_button, panel), responded_at.
**`volunteer_applications`** — id, member_id, district_id, interest, requested_task, status (`NEW`, `ASSIGNED`, `ACTIVE`, `REJECTED`), assigned_user_id, created_at.

**`import_jobs`** — id, filename, status, total_rows, inserted, updated, duplicates, failed, error_rows JSONB (satır no + hata), created_by, created_at, finished_at.

### 3.3 Medya ve Şablonlar

**`media_assets`** — id, original_filename, mime_type, size_bytes, width, height, duration_sec, sha256, storage_path, meta_media_id, meta_media_uploaded_at, meta_header_handle (şablon onayı için resumable upload handle'ı), created_by, created_at.

**`templates`**
| Kolon | Tip | Not |
|---|---|---|
| id | UUID PK | |
| name | TEXT | snake_case; UNIQUE(name, language) |
| category | `template_category` | MARKETING, UTILITY, AUTHENTICATION |
| language | TEXT | `tr` |
| parameter_format | `parameter_format` | NAMED, POSITIONAL |
| kind | `template_kind` | TEXT, IMAGE, VIDEO, CAROUSEL (filtre ve doğrulama için türetilmiş) |
| status | `template_status` | DRAFT, PENDING, APPROVED, REJECTED |
| components | JSONB | Meta formatıyla birebir |
| variable_mapping | JSONB | `{"uye_adi": "member.full_name", "ilce": "member.district.name", "etkinlik_adi": "campaign.static"}` |
| meta_template_id | TEXT NULL | |
| rejection_reason | TEXT NULL | |
| created_by, created_at, updated_at | | |

Carousel kuralları (2–10 kart, özdeş yapı, sadece MARKETING) Faz 2'de Pydantic doğrulayıcısında; DB'de `CHECK (kind <> 'CAROUSEL' OR category = 'MARKETING')` kısıtı.

### 3.4 Kampanyalar

**`campaigns`** — id, name, template_id FK, segment_id FK NULL, segment_filters_snapshot JSONB (gönderim anındaki filtre), variable_values JSONB, media_overrides JSONB (kart bazlı media_id), status (`DRAFT`, `SCHEDULED`, `RUNNING`, `PAUSED`, `COMPLETED`, `CANCELLED`, `FAILED`), scheduled_at, started_at, completed_at, rate_limit_per_sec, province_id/district_id (kapsam), created_by, created_at.

**`campaign_recipients`**
| Kolon | Not |
|---|---|
| id, campaign_id, member_id | UNIQUE(campaign_id, member_id) |
| phone_snapshot | Gönderim anındaki numara |
| status | `PENDING`, `QUEUED`, `SENT`, `DELIVERED`, `READ`, `FAILED`, **`SKIPPED_NO_CONSENT`**, `SKIPPED_INVALID` |
| wamid | UNIQUE NULL |
| attempts, last_error JSONB | Retry takibi |
| sent_at, delivered_at, read_at, replied_at | Raporlama oranları |
| button_payload | Tıklanan buton |

### 3.5 Gelen Kutusu, Mesajlar, Webhook

**`conversations`** — id, member_id FK, province_id/district_id (izolasyon için kopyalanır), status (`OPEN`, `ASSIGNED`, `RESOLVED`), assigned_user_id NULL, bot_active BOOL, last_inbound_at (24 saat sayacı), last_message_at, created_at. Kısmi UNIQUE: bir üye için aynı anda tek açık konuşma.

**`messages`**
| Kolon | Not |
|---|---|
| id, conversation_id, member_id | |
| direction | `INBOUND`, `OUTBOUND` |
| type | text, image, video, template, interactive_buttons, interactive_list, button_reply, list_reply, carousel, system |
| content | JSONB — gönderilen/alınan payload |
| wamid | UNIQUE NULL — durum takibi anahtarı |
| status | `PENDING`, `SENT`, `DELIVERED`, `READ`, `FAILED`, `RECEIVED` |
| sent_at, delivered_at, read_at, failed_at, error JSONB | |
| campaign_id, flow_run_id, sent_by_user_id | Kaynak (NULL olabilir) |
| is_mock | Mock modda üretildi mi |
| created_at | İndeks: (conversation_id, created_at) |

**`internal_notes`** — id, conversation_id, author_user_id, body, created_at.

**`webhook_events`** — id, received_at, signature_valid, event_key (UNIQUE; Meta tekrar gönderimlerinde idempotency için), payload JSONB, processed_at, error.

### 3.6 Karar Ağacı

**`flows`** — id, name, description, is_active, priority (birden çok tetikleyici eşleşirse), trigger_config JSONB (anahtar kelimeler / buton payload'ları), draft_graph JSONB (React Flow nodes+edges), published_graph JSONB, published_version INT, created_by, updated_at.

**`flow_runs`** — id, flow_id, flow_version, member_id, conversation_id, current_node_id, context JSONB (toplanan yanıtlar), status (`RUNNING`, `WAITING_INPUT`, `COMPLETED`, `HANDED_OFF`, `EXPIRED`, `FAILED`), started_at, updated_at, expires_at.

Global Opt-Out bir `flow` değil, motorun **her mesajda en önce** çalıştırdığı sabit kural olacak (öncelik çakışması riskine karşı). Seed'de yine görsel akış olarak gösterilecek ama `is_system=true` ile kilitli.

### 3.7 Görevler, Bildirimler, Denetim

**`tasks`** — id, title, description, member_id NULL, conversation_id NULL, district_id, assigned_user_id, status (`OPEN`, `IN_PROGRESS`, `DONE`), due_at, created_by, created_at.
**`notifications`** — id, user_id, type, title, body, link, read_at, created_at (NOTIFY_ADMIN çıktısı).

**`audit_logs`** — append-only
| Kolon | Not |
|---|---|
| id | BIGSERIAL |
| actor_user_id, actor_role | Sistem işlemleri için NULL / `SYSTEM` |
| action | ör. `member.delete`, `member.export`, `member.view`, `campaign.send`, `user.role_change`, `auth.login_failed`, `kvkk.erase` |
| entity_type, entity_id | |
| province_id, district_id | Bölge yöneticilerinin kendi kayıtlarını görebilmesi için |
| before, after | JSONB (PII maskeli diff) |
| ip, user_agent, request_id | |
| created_at | İndeks: (created_at DESC), (entity_type, entity_id), (actor_user_id) |

DB trigger'ı: `audit_logs` ve `consent_events` üzerinde UPDATE/DELETE → `RAISE EXCEPTION`.

### 3.8 İlişki Özeti

```mermaid
erDiagram
  provinces ||--o{ districts : ""
  districts ||--o{ members : ""
  districts ||--o{ users : "kapsam"
  members ||--o{ consent_events : ""
  members ||--o{ conversations : ""
  conversations ||--o{ messages : ""
  conversations ||--o{ internal_notes : ""
  users ||--o{ conversations : "atanan"
  templates ||--o{ campaigns : ""
  segments ||--o{ campaigns : ""
  campaigns ||--o{ campaign_recipients : ""
  members ||--o{ campaign_recipients : ""
  flows ||--o{ flow_runs : ""
  members ||--o{ event_attendances : ""
  events ||--o{ event_attendances : ""
  users ||--o{ audit_logs : ""
```

---

## 4. RBAC ve Veri İzolasyonu

### 4.1 İzin matrisi (kod içinde, `rbac/roles.py`)

| İzin | SUPER_ADMIN | PROVINCE_ADMIN | DISTRICT_ADMIN | VOLUNTEER |
|---|:-:|:-:|:-:|:-:|
| member:read | ✅ tümü | ✅ kendi ili | ✅ kendi ilçesi | ⚠️ sadece atanmış konuşmanın üyesi, sınırlı alanlar |
| member:write | ✅ | ✅ | ✅ | ❌ |
| member:delete / kvkk:erase | ✅ | ✅ | ❌ | ❌ |
| member:export | ✅ | ✅ | ✅ | ❌ |
| member:import | ✅ | ✅ | ✅ | ❌ |
| template:manage | ✅ | ❌ (okuma ✅) | ❌ (okuma ✅) | ❌ |
| campaign:send | ✅ | ✅ kendi ili | ✅ kendi ilçesi | ❌ |
| flow:manage | ✅ | ❌ | ❌ | ❌ |
| inbox:read / reply | ✅ | ✅ | ✅ | ✅ atanmış olanlar |
| inbox:assign | ✅ | ✅ | ✅ | ❌ |
| user:manage | ✅ herkes | DISTRICT_ADMIN + VOLUNTEER, kendi ili | VOLUNTEER, kendi ilçesi | ❌ |
| audit:read | ✅ tümü | kendi ili | ❌ | ❌ |

### 4.2 Uygulama
- **İki katman:** `require_permission(...)` dependency'si yetkiyi, `scope_query(stmt, Model, user)` görünürlüğü uygular.
- Bölge kapsamı tek fonksiyonda tanımlıdır; tüm liste/detay sorguları bu fonksiyondan geçer. Detay uç noktalarında kapsam dışı kayıt için **404** döner (varlığı sızdırmamak için 403 değil).
- Kullanıcı rolü veya bölgesi değiştiğinde aktif refresh token'lar iptal edilir ve `user.role_change` audit kaydı düşer.
- Test matrisi her rol × her kaynak için "görmeli / görmemeli" senaryolarını çalıştırır.
- PostgreSQL Row-Level Security ileride ikinci savunma hattı olarak eklenebilir; Faz 1'de merkezî uygulama katmanı + kapsamlı testler yeterli kabul edildi.

### 4.3 Kimlik doğrulama
- `POST /auth/login` → e-posta + parola (+ TOTP kodu, etkinse). 5 hatalı denemede 15 dk kilit.
- Access token: JWT HS256, 15 dk, `sub`, `role`, `prov`, `dist`, `jti`.
- Refresh token: 7 gün, httpOnly + Secure + SameSite=Strict cookie, DB'de hash'li, her kullanımda döndürülür; eski token yeniden kullanılırsa tüm aile iptal.
- TOTP: `/auth/2fa/setup` (otpauth URI + QR), `/auth/2fa/verify`, `/auth/2fa/disable` (parola + kod ister). `REQUIRE_2FA_FOR_SUPER_ADMIN=true` önerilir.

---

## 5. Türkçe ve Telefon İşleme

**`normalize_phone(raw) -> str | None`**
| Girdi | Çıktı |
|---|---|
| `+90 555 111 22 33` | `905551112233` |
| `0555-111-22-33` | `905551112233` |
| `5551112233` | `905551112233` |
| `0090 555 111 2233` | `905551112233` |
| `+49 151 2345 6789` | `4915123456789` (uluslararası destek) |
| `12345` | `None` → import raporunda "Geçersiz telefon" |

`phonenumbers` ile `TR` varsayılan bölgesinde ayrıştırılır, geçerlilik kontrol edilir, E.164 rakamları saklanır.

**`tr_lower` / `tr_upper`:** Python'un `str.lower()`'ı `"İ"`yi `"i̇"`ye (iki kod noktası) çevirir ve `"I"`yı `"i"` yapar; Türkçe kurallar (`I→ı`, `İ→i`) elle uygulanır. Arama için `search_key` bu fonksiyonla üretilir; böylece "ışık", "IŞIK", "Işık" aynı sonucu verir.

---

## 6. Docker Compose

| Servis | İmaj | Görev |
|---|---|---|
| `postgres` | postgres:17-alpine | Healthcheck `pg_isready`; volume `pgdata` |
| `redis` | redis:7-alpine | Healthcheck `redis-cli ping` |
| `migrate` | backend imajı | `alembic upgrade head && python -m app.seed` → bitince çıkar |
| `backend` | backend imajı | `uvicorn app.main:app --reload`, port 8000; `migrate` tamamlanınca başlar |
| `worker` | backend imajı | `celery -A app.workers.celery_app worker` |
| `beat` | backend imajı | `celery beat` (zamanlanmış kampanyalar, Faz 3) |
| `frontend` | — | Faz 4'te eklenecek |

Tek komut: `docker compose up --build`

### `.env.example` (özet)
```
APP_ENV=development
SECRET_KEY=                     # JWT imza anahtarı (zorunlu, ≥32 byte)
FIELD_ENCRYPTION_KEY=           # Fernet anahtarı (TOTP secret şifrelemesi)
DATABASE_URL=postgresql+asyncpg://crm:crm@postgres:5432/crm
REDIS_URL=redis://redis:6379/0
ACCESS_TOKEN_TTL_MIN=15
REFRESH_TOKEN_TTL_DAYS=7
REQUIRE_2FA_FOR_SUPER_ADMIN=true
CORS_ORIGINS=http://localhost:3000

WHATSAPP_MOCK_MODE=true
WHATSAPP_API_VERSION=v23.0
WHATSAPP_PHONE_NUMBER_ID=
WHATSAPP_BUSINESS_ACCOUNT_ID=
WHATSAPP_ACCESS_TOKEN=
WHATSAPP_APP_SECRET=            # X-Hub-Signature-256 doğrulaması
WHATSAPP_VERIFY_TOKEN=          # GET hub.verify_token
CAMPAIGN_DEFAULT_RATE_PER_SEC=20

SEED_ADMIN_EMAIL=admin@example.org
SEED_ADMIN_PASSWORD=            # Boşsa rastgele üretilir ve migrate loguna bir kez yazılır
SEED_DEMO_DATA=true
```
Uygulama `APP_ENV=production` iken boş/zayıf `SECRET_KEY` ile açılmayı reddeder.

---

## 7. Seed Script'i (`python -m app.seed`)

Idempotent'tir (doğal anahtarlar üzerinden upsert); iki kez çalıştırmak kopya üretmez.

1. **Bölgeler:** 81 il + 973 ilçe (`iller_ilceler.json`, plaka kodlu).
2. **Kullanıcılar:**
   - Merkez Yöneticisi (`SEED_ADMIN_EMAIL`)
   - İl Sorumlusu — İstanbul; İl Sorumlusu — Ankara
   - İlçe Sorumlusu — Kadıköy; İlçe Sorumlusu — Çankaya
   - Gönüllü — Kadıköy
   Demo kullanıcı parolaları rastgele üretilip yalnızca konsola bir kez yazılır.
3. **Demo üyeler** (`SEED_DEMO_DATA=true`): İstanbul/Ankara/İzmir ilçelerinde ~60 kurgusal üye; Türkçe karakterli isimler (Şükrü Çağlayan, İpek Öztürk, Gülşen Ağaoğlu…), karışık opt-in durumları (KVKK kapısı testi için ~%20 rızasız), etiket/ilgi alanı çeşitliliği, `consent_events` kayıtlarıyla birlikte. Telefonlar kurgusal aralıktan.
4. **Şablonlar:** 8 şablon + `ilce_etkinlikleri_carousel` (3 kart). Mock modda `APPROVED`, gerçek modda `DRAFT` olarak eklenir.
5. **Karar ağaçları:** Yeni Üye/Gönüllü Yönlendirme, Etkinlik Katılım Yanıtı, Global Opt-Out (sistem kilitli) — React Flow uyumlu `nodes/edges` JSON'u.
6. **Etkinlikler:** Kadıköy ve Çankaya'da birer örnek etkinlik + birkaç katılım kaydı.

---

## 8. Faz 1 Uç Noktaları

| Metot | Yol | Not |
|---|---|---|
| GET | `/health` | DB + Redis durumu |
| POST | `/api/v1/auth/login` | |
| POST | `/api/v1/auth/refresh` | Rotasyonlu |
| POST | `/api/v1/auth/logout` | |
| GET | `/api/v1/auth/me` | Rol, kapsam, izinler |
| POST | `/api/v1/auth/2fa/setup` · `/verify` · `/disable` | |
| GET/POST/PATCH/DELETE | `/api/v1/users` | Kapsamlı; rol değişimi audit'li |
| GET | `/api/v1/regions/provinces` · `/provinces/{id}/districts` | Kullanıcı kapsamına göre filtreli |
| GET | `/api/v1/audit-logs` | Filtre: kullanıcı, işlem, varlık, tarih |

OpenAPI: `http://localhost:8000/docs`

---

## 9. Faz 1 Kabul Kriterleri ve Doğrulama Çıktısı

Faz sonunda şu çıktılar raporlanacak:
1. `docker compose up --build` → tüm servisler healthy, `migrate` başarıyla çıkmış.
2. `docker compose exec backend pytest -q` → tüm testler geçiyor:
   - Migration: upgrade → downgrade → upgrade temiz.
   - Telefon normalizasyonu ve Türkçe harf dönüşümü tabloları.
   - Auth: hatalı parola kilidi, refresh rotasyonu ve yeniden kullanım tespiti, TOTP akışı.
   - RBAC: İstanbul il sorumlusu Ankara üyesini göremez; Kadıköy ilçe sorumlusu Üsküdar üyesini göremez; gönüllü atanmamış konuşmayı göremez; kapsam dışı detay 404 döner.
   - Audit: rol değişikliği kayıt düşürür; `UPDATE audit_logs` DB tarafından reddedilir.
   - Seed: iki kez çalıştırma sonrası satır sayıları değişmez; Türkçe karakterler bozulmadan okunur.
3. `curl` ile login → `/auth/me` → `/regions/provinces` örnek çıktıları.
4. Tablo ve satır sayıları özeti (`provinces=81`, `districts=973`, `templates=9`, `flows=3`…).
