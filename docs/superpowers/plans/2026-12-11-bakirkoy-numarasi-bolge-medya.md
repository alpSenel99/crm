# Bakırköy numarası, varsayılan bölge, mahalle ve gelen medya: uygulama planı

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Bakırköy şubesinin WhatsApp numarasına yazan herkesin Bakırköy'e ait bir kayıt olarak panele düşmesi, mahalle bilgisinin tutulması ve vatandaşın gönderdiği fotoğraf/videonun kalıcı olarak saklanıp panelde görünmesi.

**Architecture:** Mevcut FastAPI + Celery + Next.js yapısına eklenir. Varsayılan bölge bir `.env` ayarıyla tanımlanır ve webhook'ta yeni kişiye uygulanır. Mahalle, üye kaydına eklenen düz bir metin alanıdır; geçerli değerler ilçe bazında statik bir JSON listesinden gelir. Gelen medya, webhook commit'inden sonra bir Celery görevi tarafından Meta'dan indirilip mevcut `MediaAsset` deposuna yazılır.

**Tech Stack:** FastAPI, SQLAlchemy 2 (async), Alembic, Celery, httpx, pytest; Next.js 16, TanStack Query, openapi-typescript.

**Spec:** `docs/superpowers/specs/2026-12-11-vatandas-etkilesim-design.md`. Kapsam: bölüm 5.5 ve bölüm 5.1 madde 2.

## Global Constraints

- Yalnızca resmî Meta WhatsApp Cloud API; gayriresmî kütüphane yok.
- Anahtarlar ve yeni ayarlar `.env` üzerinden; koda sabit değer yazılmaz. `.env.example` güncellenir.
- Arayüz metinleri Türkçe.
- Testler Docker içinde çalışır: `docker compose exec -T backend python -m pytest -q`.
- Lint: `backend/.venv/Scripts/ruff check app tests` ve `ruff format`; `frontend` içinde `npx tsc --noEmit` ve `npx eslint src`.
- API değişince tipler yeniden üretilir: `npm --prefix frontend run gen:api`.
- Commit ve push yalnızca kullanıcı isteyince yapılır. Aşağıdaki "Commit" adımları kullanıcı onay verdiyse uygulanır; aksi hâlde atlanır.

## Review Focus

1. `WHATSAPP_DEFAULT_DISTRICT` yanlış yazılmışsa (örn. "Bakirkoy"): webhook çökmemeli; kişi bölgesiz oluşmalı ve hata loglanmalı.
2. Daha önce bölgesiz oluşmuş bir kişi tekrar yazarsa varsayılan bölge ona da atanmalı. Bölgesi dolu bir kişinin bölgesi ise asla değiştirilmemeli.
3. Meta medyayı indiremezse (süresi dolmuş, 404, ağ hatası) ya da dosya desteklenmeyen türdeyse: mesaj kaybolmamalı. `content.media_error` dolmalı ve panelde "dosya alınamadı" görünmeli.
4. Aynı fotoğraf iki kez gönderilirse: aynı `MediaAsset` yeniden kullanılmalı (sha256), iki ayrı dosya oluşmamalı.
5. Listede olmayan bir mahalle adı gönderilirse: mahalle listesi tanımlı bir ilçede 422 dönmeli. Listesi olmayan ilçelerde serbest metin kabul edilmeli.

---

### Task 1: Numaraya varsayılan bölge

**Files:**
- Modify: `backend/app/core/config.py` (yeni ayar)
- Modify: `backend/app/services/webhook.py:120-134` (`_find_or_create_member`)
- Modify: `backend/tests/conftest.py:121-124` (`REGIONS` İstanbul listesine `"Bakırköy"` eklenir)
- Modify: `.env.example`, `docs/meta-kurulum.md` (ayarın açıklaması)
- Test: `backend/tests/test_vatandas_bolge.py`

**Interfaces:**
- Produces:
  - `Settings.whatsapp_default_district: str | None`. Biçim `"İl/İlçe"`, örn. `"İstanbul/Bakırköy"`. Boşsa `None`.
  - `async def resolve_default_region(db: AsyncSession) -> tuple[int | None, int | None]` (`app/services/webhook.py`): `(province_id, district_id)` döner. Ayar yoksa ya da eşleşme bulunamazsa `(None, None)` döner; eşleşme bulunamazsa `log.error` yazar.

- [ ] **Step 1: Write the failing tests** (`tests/test_vatandas_bolge.py`)

```python
async def test_new_contact_gets_default_district(client, db, monkeypatch):
    monkeypatch.setattr(get_settings(), "whatsapp_default_district", "İstanbul/Bakırköy")
    phone = rand_phone()
    await post_signed(client, wp.inbound_message(phone, text="Merhaba"))
    member = (await db.execute(select(Member).where(Member.phone == phone))).scalar_one()
    bakirkoy = await get_district(db, "Bakırköy")
    assert (member.province_id, member.district_id) == (34, bakirkoy.id)
    conv = (await db.execute(select(Conversation).where(Conversation.member_id == member.id))).scalar_one()
    assert conv.district_id == bakirkoy.id

async def test_existing_regionless_contact_is_filled_but_regioned_is_kept(client, db, monkeypatch): ...
    # 1) ayarsız yazan kişi bölgesiz oluşur; ayar açılıp tekrar yazınca Bakırköy olur
    # 2) Kadıköy'e kayıtlı üye yazınca Kadıköy'de kalır

async def test_unknown_default_district_does_not_break_webhook(client, db, monkeypatch, caplog):
    monkeypatch.setattr(get_settings(), "whatsapp_default_district", "İstanbul/Bakirkoy")
    r = await post_signed(client, wp.inbound_message(rand_phone(), text="Merhaba"))
    assert r.status_code == 200 and r.json()["messages"] == 1
    # üye district_id None, caplog'da "WHATSAPP_DEFAULT_DISTRICT" geçen bir ERROR kaydı
```

- [ ] **Step 2: Run to verify they fail**

Run: `docker compose exec -T backend python -m pytest -q tests/test_vatandas_bolge.py`
Expected: FAIL (`whatsapp_default_district` adında bir ayar yok)

- [ ] **Step 3: Implement**
  - Ayarı ekle ve `_empty_to_none` doğrulayıcısının alan listesine yaz.
  - `resolve_default_region` fonksiyonunu yaz. İl ve ilçe adları birebir (`=`) eşleşir; ayar `/` ile bölünür.
  - `_find_or_create_member` fonksiyonu yeni kişiye, ve `district_id is None` olan mevcut kişiye, bu bölgeyi atar.
  - Ayarı `docker-compose.yml` dosyasındaki `x-backend` ortamına geçirmeye gerek yok; `env_file` zaten okuyor.

- [ ] **Step 4: Run tests to verify they pass, then the full suite**

Run: `docker compose exec -T backend python -m pytest -q`
Expected: hepsi PASS

- [ ] **Step 5: Commit** — `git add` ile ilgili dosyaları ekle, mesaj: `Numaraya varsayılan bölge: yeni kişiler Bakırköy'e düşer`

---

### Task 2: Mahalle alanı

**Files:**
- Create: `backend/app/seed/data/mahalleler.json`
- Create: `backend/alembic/versions/0004_member_neighborhood.py`
- Modify: `backend/app/models/member.py` (`Member.neighborhood`)
- Modify: `backend/app/schemas/members.py` (oluşturma, güncelleme, çıktı ve filtre şemaları)
- Modify: `backend/app/services/members.py`, `backend/app/services/segments.py:42` civarı (filtre)
- Modify: `backend/app/api/v1/regions.py` (yeni uç)
- Modify: `frontend/src/components/members/member-form.tsx`, `frontend/src/components/members/filter-form.tsx`, üye detay görünümü
- Test: `backend/tests/test_vatandas_bolge.py`

**Interfaces:**
- Produces:
  - `Member.neighborhood: Mapped[str | None]` (Text, index'li).
  - `def neighborhoods_for(province_name: str, district_name: str) -> list[str] | None` (`app/services/regions_data.py`): ilçenin mahalle listesini döner; liste tanımlı değilse `None`. JSON anahtarı `"İl/İlçe"` biçimindedir; dosya bir kez okunup önbelleğe alınır.
  - `GET /api/v1/regions/districts/{district_id}/neighborhoods` → `list[str]`. Liste tanımlı değilse boş liste döner.
  - Üye şemalarında `neighborhood: str | None` alanı; filtrede `neighborhoods_any: list[str]`.
  - Şikâyet asistanı planı ve fırsat planı bu alanı kullanır.

- [ ] **Step 1: Write the failing tests**

```python
async def test_neighborhood_list_endpoint(client, ctx, db):
    bakirkoy = await get_district(db, "Bakırköy")
    r = await client.get(f"/api/v1/regions/districts/{bakirkoy.id}/neighborhoods", headers=auth(ctx["tokens"]["super"]))
    assert r.status_code == 200 and "Yeşilköy" in r.json() and len(r.json()) == 15

async def test_member_neighborhood_validated_and_filterable(client, ctx, db): ...
    # Bakırköy üyesi "Yeşilköy" ile oluşturulur → 201, çıktıda neighborhood == "Yeşilköy"
    # Bakırköy üyesi "Moda" ile → 422
    # Kadıköy (listesi yok) üyesi "Moda" ile → 201
    # segment önizleme filtresi {"neighborhoods_any": ["Yeşilköy"]} yalnızca ilk üyeyi döner
```

- [ ] **Step 2: Run to verify they fail**

Run: `docker compose exec -T backend python -m pytest -q tests/test_vatandas_bolge.py -k neighborhood`
Expected: FAIL (404 / alan yok)

- [ ] **Step 3: Implement**
  - `mahalleler.json` içeriği, Bakırköy'ün 15 mahallesi:

    ```json
    {"İstanbul/Bakırköy": ["Ataköy 1. Kısım", "Ataköy 2-5-6. Kısım", "Ataköy 3-4-11. Kısım", "Ataköy 7-8-9-10. Kısım", "Basınköy", "Cevizlik", "Kartaltepe", "Osmaniye", "Sakızağacı", "Şenlikköy", "Yenimahalle", "Yeşilköy", "Yeşilyurt", "Zeytinlik", "Zuhuratbaba"]}
    ```

    Uygulamadan önce bu listeyi Bakırköy Belediyesi'nin güncel mahalle listesiyle karşılaştır.
  - Migration 0004: `members.neighborhood` sütununu ve index'ini ekler. `downgrade` ikisini de kaldırır.
  - Doğrulama üye servisinde yapılır: ilçenin listesi varsa değer listede olmalı, yoksa 422 ve şu mesaj döner: `"Mahalle bu ilçenin listesinde yok."`
  - Arayüz:
    - Üye formunda ilçe seçilince mahalle alanı gelir. Listesi olan ilçede açılır liste, listesi olmayan ilçede metin kutusu olur.
    - Filtre formuna çoklu mahalle seçimi eklenir.
    - Üye detayında mahalle gösterilir.
  - Sonra tipleri yeniden üret: `npm --prefix frontend run gen:api`.

- [ ] **Step 4: Verify**

Run: `docker compose exec -T backend python -m pytest -q` ve `frontend` içinde `npx tsc --noEmit && npx eslint src`
Expected: hepsi PASS. Panelde bir Bakırköy üyesine mahalle seçilip kaydedilebiliyor.

- [ ] **Step 5: Commit** — mesaj: `Üyeye mahalle alanı ve Bakırköy mahalle listesi`

---

### Task 3: Gelen fotoğraf ve videoyu indirip saklama

**Files:**
- Modify: `backend/app/whatsapp/client.py` (Protocol, `CloudApiClient`, `MockClient`)
- Modify: `backend/app/services/media.py` (`store_media` parametresi)
- Modify: `backend/app/services/webhook.py` (`ProcessSummary`, `handle_inbound`)
- Modify: `backend/app/api/v1/webhooks.py:85` (commit sonrası görev kuyruğa)
- Modify: `backend/app/workers/tasks.py` (yeni görev)
- Modify: `frontend/src/components/wa/bubble.tsx:153-160` (görsel ve video önizleme)
- Test: `backend/tests/test_vatandas_medya.py`

**Interfaces:**
- Produces:
  - `WhatsAppClient.download_media(media_id: str) -> tuple[bytes, str]`: `(veri, mime_type)` döner.
    - `CloudApiClient`: `GET {base}/{media_id}` ile `{"url", "mime_type"}` alınır, ardından `GET url` yetki başlığıyla çağrılır. Hata olursa `WhatsAppApiError`.
    - `MockClient`: `self.media: dict[str, tuple[bytes, str]]` sözlüğünden okur; kayıt yoksa 404 kodlu `WhatsAppApiError` fırlatır.
  - `store_media(..., upload_to_meta: bool = True)`: `False` ise Meta'ya yükleme yapılmaz. Gelen medya için `False` ve `for_template_example=False` verilir.
  - `ProcessSummary.media_message_ids: list[uuid.UUID]`.
  - Celery görevi `media.fetch_inbound` (`fetch_inbound_media(message_id: str) -> None`):
    - Başarılı olursa `Message.content["asset_id"] = str(asset.id)` yazar.
    - Kalıcı hatada (404, desteklenmeyen tür, boyut aşımı) `content["media_error"]` alanına Türkçe bir açıklama yazar.
    - Geçici hatada üstel beklemeyle en fazla 3 kez tekrar dener.
  - Plan 2'deki şikâyet kaydı, kanıt dosyalarını `content["asset_id"]` üzerinden bulur.

- [ ] **Step 1: Write the failing tests** (`tests/test_vatandas_medya.py`)

```python
async def test_inbound_image_is_downloaded_and_stored(client, db, mock_client): ...
    # mock_client.media["mid-1"] = (geçerli küçük bir PNG baytları, "image/png")
    # inbound_message(kind="image", media_id="mid-1") gönderilir
    # görev doğrudan çağrılır (await _fetch(db, msg.id) ya da celery eager)
    # Message.content["asset_id"] dolu; MediaAsset.mime_type == "image/png"; dosya diskte var

async def test_same_image_twice_reuses_asset(...): ...   # iki mesaj aynı asset_id'yi gösterir
async def test_missing_media_marks_error_without_losing_message(...): ...
    # kayıtsız media_id → content["media_error"] == "Dosya Meta'dan alınamadı (süresi dolmuş olabilir)."
async def test_unsupported_media_type_marks_error(...): ...   # ör. b"GIF89a..." → media_error dolu
```

`webhook_payloads.inbound_message` fonksiyonuna `kind="image" | "video"` ve `media_id`, `mime_type`, `caption` parametreleri eklenir.

- [ ] **Step 2: Run to verify they fail**

Run: `docker compose exec -T backend python -m pytest -q tests/test_vatandas_medya.py`
Expected: FAIL (`download_media` tanımlı değil)

- [ ] **Step 3: Implement**
  - Görev mantığı, mevcut `_run_async` kalıbıyla `async def _fetch(db, message_id)` adlı test edilebilir bir fonksiyonda durur.
  - Webhook ucu commit'ten **sonra** `fetch_inbound_media.delay(str(id))` çağırır. Commit'ten önce çağrılırsa görev mesajı henüz bulamaz.
  - `MediaValidationError` kalıcı hata sayılır.

- [ ] **Step 4: Arayüz**
  - `bubble.tsx` içinde, `asset_id` varsa küçük bir önizleme gösterilir. Dosya `GET /api/v1/media/{id}/file` ucundan yetkili istekle blob olarak alınır; tıklanınca tam boyut açılır. Video için `<video controls>` kullanılır.
  - `media_error` varsa hata metni gri olarak yazılır. İkisi de yoksa "Dosya alınıyor…" yazılır.

- [ ] **Step 5: Verify**

Run: tam test paketi ve frontend lint.
Simülatörde de denenebilir olması için `api/v1/simulator.py` fotoğraf göndermeyi desteklemiyorsa bu adımda bir "Fotoğraf ekle" seçeneği eklenir: dosya `MockClient.media` sözlüğüne kaydedilip `kind="image"` gönderilir.
Expected: gelen kutusunda gönderilen fotoğraf önizlemesi görünür.

- [ ] **Step 6: Commit** — mesaj: `Gelen fotoğraf ve videolar indirilip saklanır, panelde önizlenir`

---

### Task 4: Bakırköy numarasının gerçek bağlantısı (operasyonel)

Bu görev kod değil, kullanıcıyla birlikte yapılan bir kurulum. Gizli değerleri kullanıcı kendisi `.env` dosyasına yazar; sohbete yapıştırmaz.

- [ ] Meta Business hesabı şube adına açılır. Numara `docs/meta-kurulum.md` adımlarıyla eklenir.
- [ ] `.env` dosyasına Meta anahtarları, `WHATSAPP_MOCK_MODE=false` ve `WHATSAPP_DEFAULT_DISTRICT=İstanbul/Bakırköy` yazılır. Sonra şu komut çalıştırılır: `docker compose up -d --force-recreate backend worker beat`.
- [ ] Panelde **WhatsApp bağlantısı** sayfasındaki adımların hepsi yeşil olur.
- [ ] Bir telefondan numaraya fotoğraflı mesaj atılır. Panelde Bakırköy'e düşmüş bir konuşma ve fotoğrafın önizlemesi görünür.
- [ ] Panelden o konuşmaya cevap yazılır ve telefona ulaştığı görülür.
