# Yapay zekâlı şikâyet asistanı ve mercii e-postası: uygulama planı

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Vatandaşın WhatsApp'tan yazdığı şikâyeti yapay zekânın anlayıp cevaplaması ya da görevliye taslak bırakması, şikâyetin panelde takip edilen bir kayıt olması ve görevlinin onayıyla ilgili merciye e-postayla iletilmesi.

**Architecture:**
- **Tetikleme:** Hiçbir karar ağacının yakalamadığı gelen mesajlar, webhook commit'inden sonra Celery'ye "asistan" işi olarak verilir. İş, aynı konuşmadaki ardışık mesajları (yazı ve fotoğraflar) birlikte işlemek için kısa bir gecikmeyle çalışır.
- **Yapay zekâ çağrıları:** Hepsi `app/ai/` altındaki sağlayıcı katmanından geçer. Bu katmanın iki uygulaması var: gerçek Claude ve testler/geliştirme için kural tabanlı sahte (mock) sağlayıcı. Kişisel bilgiler gönderilmeden önce maskelenir.
- **Çıktı:** Asistanın kararı bir `Complaint` kaydına yazılır. Mercii e-postası SMTP üzerinden gider; SMTP ayarı yoksa sahte (mock) posta kutusuna düşer.

**Tech Stack:** FastAPI, SQLAlchemy 2, Alembic, Celery/Redis, resmî `anthropic` Python SDK, `aiosmtplib`, pytest; Next.js 16.

**Spec:** `docs/superpowers/specs/2026-12-11-vatandas-etkilesim-design.md`. Kapsam: bölüm 5.1, 5.2 ve 5.6; bölüm 6'daki asistan maddeleri.

**Önkoşul:** Plan 1 (`2026-12-11-bakirkoy-numarasi-bolge-medya.md`) tamamlanmış olmalı. Bu plan `Member.neighborhood`, `Message.content["asset_id"]` ve varsayılan bölgeyi kullanır.

## Global Constraints

- Plan 1'in Global Constraints maddelerinin hepsi geçerli: resmî Meta API, `.env`, Türkçe arayüz, Docker içinde test, lint, commit ancak kullanıcı isteyince.
- Yapay zekâ kodunu yazmadan önce `claude-api` skill'i yüklenir. Model kimliği `.env` ayarından gelir; varsayılan değer `claude-sonnet-5-5`.
- Kişisel bilgi (telefon, TC kimlik, e-posta, IBAN, üyenin adı) yapay zekâ servisine **asla** maskelenmeden gitmez.
- Yapay zekâ söz vermez. Sistem talimatında şu cümle birebir yer alır: "Asla 'çözeceğiz', 'halledeceğiz' gibi söz vermeyin; 'ilettik, takip ediyoruz' deyin."
- İlk asistan cevabının başında şu metin **birebir** yer alır: `Merhaba, ben Zafer Partisi Bakırköy'ün yapay zekâ destekli asistanıyım. İstediğiniz an "görevli" yazarak bir görevliye bağlanabilirsiniz.`
- Mercii e-posta adresi yalnızca `authorities` tablosundan seçilir; yapay zekânın ürettiği bir adres kullanılmaz.
- Mercie giden e-postada vatandaşın adı ve telefonu varsayılan olarak yer almaz.
- Yapay zekâ harcama sınırı `.env` ayarıyla belirlenir; varsayılan aylık 50 dolar.

## Review Focus

1. **Görevli devraldıysa asistan susmalı.** Görevli konuşmayı devralmışsa (`conversation.bot_active == False`) ya da vatandaş "görevli" yazdıysa asistan hiçbir şey göndermemeli. Görevlinin cevabının üstüne bot konuşmamalı.
2. **Peş peşe mesajlar tek şikâyet olmalı.** Vatandaş 10 saniye içinde bir metin ve 3 fotoğraf atarsa tek bir şikâyet oluşmalı ve tek bir cevap gitmeli; 4 ayrı cevap gitmemeli.
3. **Yapay zekâ servisi hata verirse şikâyet kaybolmamalı.** Hata, zaman aşımı, bozuk JSON ya da bütçe aşımı durumunda vatandaşa yanlış ya da yarım bir cevap gitmemeli. Şikâyet "görevli incelemeli" olarak düşmeli ve vatandaşa sabit bir alındı mesajı gitmeli.
4. **Uydurma mercii reddedilmeli.** Yapay zekâ listede olmayan bir mercii kimliği önerirse o öneri yok sayılmalı ve şikâyet merciisiz kalmalı.
5. **Durum haberi 24 saat sonra da gitmeli.** Vatandaşın son mesajından 24 saatten fazla geçtiyse durum haberi şablonla gitmeli. Vatandaşın pazarlama izni yoksa bile şikâyetle ilgili bu bilgi mesajı gönderilebilmeli; kampanyaya ise yine giremez.

---

### Task 1: Yapay zekâ sağlayıcı katmanı, kişisel bilgi maskeleme ve harcama takibi

**Files:**
- Create: `backend/app/ai/__init__.py`, `backend/app/ai/provider.py`, `backend/app/ai/redact.py`, `backend/app/ai/usage.py`
- Create: `backend/alembic/versions/0005_ai_usage.py`
- Create: `backend/app/models/ai.py` (`AiUsage`)
- Modify: `backend/app/core/config.py`, `backend/pyproject.toml` (`anthropic`), `.env.example`
- Modify: `backend/app/services/health.py` (yeni `ai_budget` kontrolü)
- Test: `backend/tests/test_ai_katmani.py`

**Interfaces:**
- Produces:
  - Ayarlar:
    - `ai_provider: Literal["mock", "anthropic"] = "mock"`
    - `anthropic_api_key: str | None`
    - `ai_model: str = "claude-sonnet-5-5"`
    - `ai_monthly_budget_usd: float = 50.0`
    - `ai_price_in_per_mtok: float`, `ai_price_out_per_mtok: float`: modelin güncel fiyatı `claude-api` skill'inden alınır.
    - Production guard: `ai_provider == "anthropic"` ise `anthropic_api_key` zorunlu.
  - `class AiResult(BaseModel)`: `data: dict[str, Any]`, `input_tokens: int`, `output_tokens: int`.
  - `class AiProvider(Protocol)`: `async def complete_json(self, *, system: str, user: str, schema: dict[str, Any]) -> AiResult`. JSON şemaya uymayan çıktıda `AiError` fırlatır.
  - `class AiError(Exception)`, `class AiBudgetExceeded(AiError)`.
  - `def get_ai_provider() -> AiProvider` ve `def set_ai_provider(p: AiProvider | None) -> None`: `get_whatsapp_client` kalıbıyla aynı.
  - `class MockAiProvider`: kural tabanlıdır. Metindeki anahtar kelimelerden kategori seçer (örn. "çöp" → "Temizlik ve çöp"). Testler `MockAiProvider.next_response: dict | None` alanına istedikleri cevabı koyabilir.
  - `def redact(text: str, *, names: list[str]) -> str`. Değiştirmeler:
    - telefon → `[TELEFON]`
    - 11 haneli ve TC algoritmasına uyan sayı → `[TC]`
    - e-posta → `[EPOSTA]`
    - `TR` ile başlayan IBAN → `[IBAN]`
    - `names` içindeki ad ve soyadlar, büyük-küçük harf ve Türkçe karakter duyarsız olarak → `[AD]`
  - `async def record_usage(db, result: AiResult) -> None` ve `async def ensure_budget(db) -> None`. İçinde bulunulan ayın harcaması sınırı geçtiyse `AiBudgetExceeded` fırlatır.

- [ ] **Step 1: Write the failing tests**

```python
def test_redact_masks_personal_data():
    t = "Ben Ayşe Yılmaz, 0555 111 22 33, TC 10000000146, ayse@ornek.com, TR330006100519786457841326"
    out = redact(t, names=["Ayşe Yılmaz"])
    assert out == "Ben [AD] [AD], [TELEFON], TC [TC], [EPOSTA], [IBAN]"
    assert redact("Sokakta 12345678901 numaralı direk", names=[]) == "Sokakta 12345678901 numaralı direk"  # TC algoritmasına uymuyor

async def test_budget_exceeded_raises(db, monkeypatch): ...
    # ai_monthly_budget_usd=0.01; record_usage ile 1M giriş tokeni yaz; ensure_budget → AiBudgetExceeded

async def test_health_reports_ai_budget(db): ...
    # harcama sınırın %80'ini geçince "ai_budget" kontrolü "warn", %100'ü geçince "error" olur

async def test_anthropic_provider_parses_json_and_counts_tokens(): ...
    # httpx.MockTransport ile sahte Anthropic cevabı; AiResult.data ve token sayıları doğru
    # şemaya uymayan cevapta AiError fırlar
```

- [ ] **Step 2: Run to verify they fail** — `docker compose exec -T backend python -m pytest -q tests/test_ai_katmani.py`. Beklenen: FAIL (modül yok).

- [ ] **Step 3: Implement**
  - `AnthropicProvider` sınıfını, `claude-api` skill'indeki yapılandırılmış çıktı yöntemiyle yaz. Ham metinden JSON ayıklamaya çalışma.
  - Zaman aşımı 30 saniye olsun.
  - SDK'ya test için `http_client` verilebilmeli; `MockTransport` testi bunu kullanır.
  - Fiyat ayarlarına `.env.example` içinde açıklama satırı ekle.

- [ ] **Step 4: Verify** — tam test paketi ve ruff. Beklenen: hepsi PASS.

- [ ] **Step 5: Commit** — mesaj: `Yapay zekâ sağlayıcı katmanı, kişisel bilgi maskeleme ve harcama sınırı`

---

### Task 2: Şikâyet ve mercii veri modeli, mercii rehberi ekranı

**Files:**
- Create: `backend/app/models/complaint.py` (`Authority`, `Complaint`)
- Create: `backend/alembic/versions/0006_complaints.py`
- Create: `backend/app/schemas/complaints.py`, `backend/app/api/v1/authorities.py`
- Modify: `backend/app/models/enums.py`, `backend/app/models/__init__.py`, `backend/app/rbac/roles.py`, `backend/app/api/v1/router.py`
- Modify: `backend/app/models/conversation.py` (`Conversation.assistant_intro_sent_at`)
- Create: `frontend/src/app/(panel)/merciler/page.tsx`, `frontend/src/app/(panel)/merciler/view.tsx`
- Modify: `frontend/src/components/shell/nav.ts`
- Test: `backend/tests/test_sikayetler.py`

**Interfaces:**
- Produces:
  - `class ComplaintStatus(StrEnum)`: `NEW`, `FORWARDED`, `REPLIED`, `RESOLVED`, `CLOSED`. Türkçe etiketleri: Yeni, İletildi, Cevap geldi, Çözüldü, Kapatıldı.
  - `class Urgency(StrEnum)`: `LOW`, `NORMAL`, `HIGH`.
  - `Authority`:
    - `id`, `name: str`, `email: str`, `categories: list[str]`, `notes: str | None`, `is_active: bool`
    - `province_id`, `district_id`: kapsam. Boşsa mercii her yerde geçerlidir.
  - `Complaint`:
    - Kimlikler ve bölge: `id`, `member_id`, `conversation_id`, `province_id`, `district_id`
    - İçerik: `category: str | None`, `neighborhood: str | None`, `location_text: str | None`, `urgency: Urgency`, `summary: str`
    - Durum: `status: ComplaintStatus`, `needs_review: bool`, `review_reason: str | None`
    - Mercii: `authority_id: UUID | None`
    - Taslaklar: `draft_reply: str | None`, `email_subject: str | None`, `email_body: str | None`
    - Kanıt: `evidence_asset_ids: list[UUID]`, `message_ids: list[UUID]`
    - Yapay zekâ: `ai_confidence: float | None`
    - Görevli: `assigned_user_id`
    - Zaman damgaları: `forwarded_at`, `resolved_at` ve ortak zaman alanları
  - `COMPLAINT_CATEGORIES`, tasarımdaki 10 kategori birebir: Yol ve kaldırım, Temizlik ve çöp, Park ve yeşil alan, Su ve kanalizasyon, Elektrik ve aydınlatma, Ulaşım, Gürültü, Güvenlik, Sosyal yardım, Diğer. Başlangıç listesidir; panelden düzenleme bu planın kapsamı dışında.
  - Yetkiler:
    - `Perm.COMPLAINT_READ = "complaint:read"`: `INBOX_READ` sahibi bütün rollere verilir. Gönüllü yalnızca kendisine atananları görür.
    - `Perm.COMPLAINT_MANAGE = "complaint:manage"`: ilçe yöneticisi ve üstü.
    - `Perm.AUTHORITY_MANAGE = "authority:manage"`: ilçe yöneticisi ve üstü, kendi bölgesinde.
  - Mercii API'si: `GET/POST /api/v1/authorities`, `PATCH /api/v1/authorities/{id}`. Bölge kapsamı mevcut `scope_query` kuralıyla uygulanır.

- [ ] **Step 1: Write the failing tests**

```python
async def test_authority_crud_is_region_scoped(client, ctx, db): ...
    # ilçe yöneticisi (Kadıköy) kendi ilçesine mercii ekler → 201; Üsküdar'a ekleyemez → 403
    # gönüllü mercii ekleyemez → 403; e-posta geçersizse 422

async def test_complaint_table_roundtrip(db): ...  # Complaint oluşur; varsayılan status NEW, needs_review False
```

- [ ] **Step 2: Run to verify they fail.**

- [ ] **Step 3: Implement** — modelleri, migration'ı (`downgrade` dahil), şemaları ve uçları yaz.
  - Panelde "Merciler" sayfası bir tablo ve ekle/düzenle penceresinden oluşur. Kategoriler `COMPLAINT_CATEGORIES` listesinden çoklu seçimle girilir.
  - Menüde "Merciler" maddesi "İletişim" grubuna, `authority:manage` izniyle eklenir.

- [ ] **Step 4: Verify** — tam test paketi, `gen:api`, frontend lint. Panelde bir mercii eklenip düzenlenebilir.

- [ ] **Step 5: Commit** — mesaj: `Şikâyet ve mercii modeli, mercii rehberi sayfası`

---

### Task 3: Şikâyet asistanı (mesajları anlama, cevap ya da taslak)

**Files:**
- Create: `backend/app/services/assistant.py`, `backend/app/ai/prompts.py`
- Modify: `backend/app/services/webhook.py` (`InboundEvent.handled_by_flow: bool = False`)
- Modify: `backend/app/flows/engine.py:80-85` (`on_inbound` olayı işaretler)
- Modify: `backend/app/api/v1/webhooks.py` (commit sonrası asistan işi kuyruğa)
- Modify: `backend/app/workers/tasks.py` (`assistant.process_conversation`)
- Modify: `backend/app/seed/data/flows.json` ve tohumlama (aşağıdaki "merhaba" kararı)
- Test: `backend/tests/test_asistan.py`

**Interfaces:**
- Consumes:
  - Task 1: `get_ai_provider`, `redact`, `ensure_budget`, `record_usage`
  - Task 2: `Complaint`, `Authority`, `COMPLAINT_CATEGORIES`
  - Plan 1: `Member.neighborhood`, `content["asset_id"]`
  - Mevcut: `messaging.send_text(db, client, member, body)`
- Produces:
  - `ASSISTANT_DELAY_SEC = 15`
  - `async def process_conversation(db, conversation_id: UUID, *, client: WhatsAppClient, ai: AiProvider) -> Complaint | None`:
    - Konuşmada, asistanın henüz işlemediği bütün gelen mesajları toplar. İşlenme `message.content["assistant_done"] = True` ile işaretlenir.
    - Yapay zekâya şunları gönderir: maskelenmiş metin, fotoğraf/video sayısı, ilçenin mahalle listesi, kategori listesi ve aktif merciler (`id`, ad, kategoriler).
  - `ASSISTANT_SCHEMA` (JSON şema) alanları:
    - `intent`: `"complaint" | "question" | "greeting" | "off_topic" | "sensitive"`
    - `category`, `neighborhood`, `location_text`
    - `urgency`: `"LOW" | "NORMAL" | "HIGH"`
    - `summary`
    - `missing: list[str]`
    - `reply_text`
    - `authority_id: str | None`
    - `email_subject`, `email_body`
    - `confidence: float (0..1)`
  - Ayar `assistant_auto_reply: bool = True` (`.env`: `ASSISTANT_AUTO_REPLY`).
  - Otomatik gönderme kuralı: cevap ancak şu üç koşul birlikte sağlanırsa doğrudan gider:
    - `assistant_auto_reply` açık,
    - `confidence >= 0.8`,
    - `intent in {"complaint", "question", "greeting"}`.

    `missing` doluysa `reply_text` eksik bilgiyi soran cevaptır ve aynı kurala tabidir.
  - Bunun dışındaki her durumda (`off_topic`, `sensitive`, düşük güven, otomatik cevap kapalı) cevap gönderilmez:
    - cevap `draft_reply` olarak kalır ve `needs_review = True` olur,
    - konuşmanın ilçesindeki yöneticilere `Notification(type="complaint_review", link="/sikayetler/{id}")` gider,
    - `greeting` ya da `off_topic` olup şikâyet açılmadıysa bildirimin bağlantısı konuşmaya gider.
  - Sabit alındı mesajı (yapay zekâ hata verdiğinde ya da bütçe aşıldığında gönderilir): `Mesajınızı aldık, bir görevlimiz en kısa sürede inceleyecek.`

- [ ] **Step 1: Write the failing tests** (`tests/test_asistan.py`; `MockAiProvider.next_response` ile yönlendirilir)

```python
async def test_routine_complaint_auto_reply_creates_complaint(db, ...): ...
    # "Yeşilköy'de çöpler 3 gündür alınmıyor" + confidence 0.9 → Complaint(category="Temizlik ve çöp",
    # neighborhood="Yeşilköy", needs_review=False); mock WhatsApp'a tek metin gider ve başında tanıtım cümlesi vardır

async def test_sensitive_goes_to_draft_and_notifies(db, ...): ...
    # intent="sensitive" → mesaj GİTMEZ; needs_review=True, draft_reply dolu, ilçe yöneticisine bildirim

async def test_intro_sent_only_once(db, ...): ...  # ikinci şikâyette tanıtım cümlesi yok

async def test_burst_messages_make_one_complaint(db, ...): ...
    # 1 metin + 2 fotoğraf (asset_id'li) → process_conversation bir kez → 1 Complaint, evidence_asset_ids 2 öğe, 1 cevap

async def test_bot_inactive_or_gorevli_keyword_silences_assistant(db, ...): ...
    # conv.bot_active=False → hiçbir şey gönderilmez, yapay zekâ çağrılmaz
    # vatandaş "görevli" yazar → bot_active=False olur, "Sizi bir görevlimize aktarıyorum." gider, yöneticiye bildirim gider

async def test_ai_failure_and_budget_fall_back_to_review(db, ...): ...
    # sağlayıcı AiError fırlatır → sabit alındı mesajı, needs_review=True, review_reason="Yapay zekâ cevap veremedi"

async def test_unknown_authority_id_is_ignored(db, ...): ...  # authority_id uydurma → Complaint.authority_id None

async def test_ai_sees_no_personal_data(db, ...): ...
    # mock sağlayıcının aldığı user metninde üyenin telefonu ve adı geçmez

async def test_flow_handled_messages_skip_assistant(client, db, ...): ...
    # "durdur" yazan için handled_by_flow=True; asistan işi kuyruğa alınmaz
```

- [ ] **Step 2: Run to verify they fail.**

- [ ] **Step 3: Implement**
  - **Kuyruğa alma:** Webhook ucu commit'ten sonra, `handled_by_flow` değeri `False` olan ve türü metin/fotoğraf/video olan her olay için `process_conversation_task.apply_async(args=[conv_id], countdown=ASSISTANT_DELAY_SEC)` çağırır. Aynı konuşma için bekleyen bir iş varsa ikincisi eklenmez: Redis'te `assistant:pending:{conv_id}` anahtarı `SET NX EX 60`. Görev başında bu anahtar silinir, ardından konuşma kilidi alınır.
  - **Şikâyet kaydı:** Vatandaşın `NEW` durumda açık bir şikâyeti varsa yeni bilgi o şikâyete eklenir; yoksa yeni şikâyet açılır. `greeting` ve `off_topic` niyetleri şikâyet açmaz.
  - **"merhaba" kararı:** Tohumdaki "Yeni Üye / Gönüllü Yönlendirme" akışının `match` değeri `contains_normalized` yerine `exact_normalized` yapılır. Böylece yalnızca "merhaba" ya da "selam" yazan kişi akışa girer; "Merhaba, sokağımızda…" gibi bir şikâyet cümlesi asistana gider. Mevcut veritabanları için bu değişiklik `0006` migration'ında `flows` tablosu güncellenerek yapılır. **Bu, mevcut bir davranışın değişmesidir; uygulamadan önce kullanıcıya söylenir.**

- [ ] **Step 4: Verify** — tam test paketi. Simülatörde "Yeşilköy'de sokak lambası yanmıyor" yazılır; 15 saniye içinde cevap gelir ve panelde bir şikâyet oluşur.

- [ ] **Step 5: Commit** — mesaj: `Yapay zekâlı şikâyet asistanı`

---

### Task 4: Şikâyet ekranları, mercie e-posta ve vatandaşa durum haberi

**Files:**
- Create: `backend/app/services/mailer.py`, `backend/app/api/v1/complaints.py`, `backend/app/services/complaints.py`
- Modify: `backend/app/core/config.py`, `.env.example`, `backend/pyproject.toml` (`aiosmtplib`)
- Modify: `backend/app/services/messaging.py` (`send_template` için `transactional` parametresi)
- Modify: `backend/app/seed/data/templates.json` (yeni şablon `sikayet_durumu`)
- Create: `frontend/src/app/(panel)/sikayetler/{page,view}.tsx`, `frontend/src/app/(panel)/sikayetler/[id]/{page,view}.tsx`
- Modify: `frontend/src/components/shell/nav.ts`, `frontend/src/lib/labels.ts`
- Test: `backend/tests/test_sikayetler.py`

**Interfaces:**
- Consumes:
  - Task 2'deki modeller
  - Task 3'ün doldurduğu `draft_reply`, `email_subject` ve `email_body` alanları
- Produces:
  - Ayarlar: `smtp_host`, `smtp_port = 587`, `smtp_user`, `smtp_password`, `smtp_from`, `smtp_starttls = True`. `smtp_host` boşsa sahte posta kutusu kullanılır.
  - `class Mailer(Protocol)`: `async def send(self, *, to: str, subject: str, body: str, attachments: list[tuple[str, bytes, str]]) -> str` (mesaj kimliği döner).
  - `MockMailer.outbox: list[dict]`; `get_mailer()` ve `set_mailer()` fonksiyonları.
  - `send_template(..., transactional: bool = False)`:
    - `True` ise opt-in kapısı atlanır, ama yalnızca şablon kategorisi `UTILITY` ise. Değilse `WhatsAppError` fırlatır.
    - Bu çağrı denetim kaydına `reason="complaint_status"` ile yazılır.
  - Şablon `sikayet_durumu` (UTILITY): `Sayın {{uye_adi}}, "{{konu}}" konulu başvurunuzun durumu güncellendi: {{durum}}. Sorularınız için bu numaraya yazabilirsiniz.`
  - API (bütün uçlar bölge kapsamında):
    - `GET /api/v1/complaints?status=&category=&needs_review=&page=`
    - `GET /api/v1/complaints/{id}`: şikâyet ve kanıt dosyaları; konuşma mesajları mevcut inbox uçlarından alınır.
    - `POST /api/v1/complaints/{id}/reply {text}`: taslağı gönderir, `needs_review=False` yapar.
    - `POST /api/v1/complaints/{id}/forward {authority_id, subject, body, include_identity: bool, identity_consent_confirmed: bool}`. `include_identity` doğruysa `identity_consent_confirmed` de doğru olmalıdır, yoksa 422 döner. Kanıt dosyaları e-postaya eklenir; toplam 15 MB'ı aşarsa fazlası eklenmez ve gövdeye "x dosya boyut nedeniyle eklenmedi" notu yazılır. Durum `FORWARDED` olur.
    - `PATCH /api/v1/complaints/{id} {status?, category?, authority_id?, assigned_user_id?}`
  - Durum haberi metinleri:
    - FORWARDED → `ilgili kuruma iletildi`
    - REPLIED → `kurumdan cevap alındı`
    - RESOLVED → `çözüldü olarak işaretlendi`
    - CLOSED için haber gönderilmez.
    - 24 saat penceresi açıksa düz metin, kapalıysa `sikayet_durumu` şablonu kullanılır (`transactional=True`).

- [ ] **Step 1: Write the failing tests**

```python
async def test_forward_sends_email_without_identity_by_default(client, ctx, ...): ...
    # MockMailer.outbox[0]: to == authority.email; body'de üyenin telefonu ve adı YOK; fotoğraf ekli
    # complaint.status == FORWARDED; denetim kaydı "complaint.forward"

async def test_forward_with_identity_requires_consent_flag(client, ctx, ...): ...  # 422, sonra doğruyla 200 ve ad gövdede

async def test_status_change_notifies_citizen_inside_and_outside_window(client, ctx, ...): ...
    # last_inbound_at şimdi → düz metin; 3 gün önce ve opt_in False → sikayet_durumu şablonu gider

async def test_transactional_rejects_marketing_template(db, ...): ...  # MARKETING şablon + transactional=True → WhatsAppError

async def test_volunteer_sees_only_assigned_and_cannot_forward(client, ctx, ...): ...

async def test_smtp_failure_keeps_status_and_returns_502(client, ctx, ...): ...
    # mailer hata fırlatır → 502 "E-posta gönderilemedi: ..."; durum NEW olarak kalır
```

- [ ] **Step 2: Run to verify they fail.**

- [ ] **Step 3: Implement backend** — `AioSmtpMailer`, servis ve uçlar.

- [ ] **Step 4: Implement frontend**
  - **"Şikâyetler" listesi:** "Günlük iş" menü grubunda yer alır. Durum ve kategori süzgeçleri ile "İnceleme bekleyenler" sekmesi vardır. Sütunlar: tarih, mahalle, kategori, özet, durum, aciliyet.
  - **Detay sayfası:**
    - Solda konuşma: mevcut `Bubble` bileşeniyle mesajlar ve kanıt önizlemeleri.
    - Sağda yapay zekâ analizi: kategori, yer, aciliyet, güven puanı.
    - **Cevap taslağı:** düzenlenebilir alan ve "Vatandaşa gönder" düğmesi.
    - **Mercie ilet penceresi:** mercii seçimi, düzenlenebilir konu ve gövde, "Vatandaşın kimliğini ekle" kutusu. Kutu işaretlenince "Vatandaş adının iletilmesine izin verdi" onay kutusu açılır.
    - **Durum seçici.**
  - Menüdeki sayaç, inceleme bekleyen şikâyet sayısını gösterir.

- [ ] **Step 5: Verify** — tam test paketi, `gen:api`, lint. Uçtan uca: simülatörden şikâyet → panelde görünür → mercie iletilir (sahte posta kutusu) → vatandaşa "iletildi" haberi simülatöre düşer.

- [ ] **Step 6: Playwright** — `frontend/e2e/panel.spec.ts` dosyasına "şikâyet mercie iletilir" testi eklenir. Test, simülatör API'siyle şikâyet oluşturur ve iletmeyi yapar.

- [ ] **Step 7: Commit** — mesaj: `Şikâyet ekranları, mercie e-posta ve vatandaşa durum haberi`

---

### Task 5: Canlıya geçiş (operasyonel)

- [ ] `.env` dosyasına `AI_PROVIDER=anthropic`, `ANTHROPIC_API_KEY` ve SMTP bilgileri kullanıcı tarafından yazılır.
- [ ] `sikayet_durumu` şablonu Meta onayına gönderilir.
- [ ] Bakırköy için gerçek mercii listesi ve e-posta adresleri şube tarafından girilir.
- [ ] İlk hafta bütün cevaplar görevli onayından geçsin diye otomatik gönderme kapalı başlatılır. Bunun için `.env` dosyasında `ASSISTANT_AUTO_REPLY=false` yazılır (Task 3'te ayar olarak eklenir, varsayılan değeri `true`).
- [ ] Aydınlatma metnine yapay zekâ servisi ve yurt dışı aktarım bilgisi eklenir; hukuk birimi onaylar.
