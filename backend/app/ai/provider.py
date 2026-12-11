"""Yapay zekâ sağlayıcıları.

`AnthropicProvider` Claude API'ye yapılandırılmış çıktı (JSON şema) isteği atar. `MockAiProvider`
(AI_PROVIDER=mock) hiçbir dış isteğe çıkmaz; anahtar kelimelere bakarak kategori seçer. Sağlayıcıya giden
metin çağıran tarafta `redact` ile maskelenmiş olmalıdır; harcama `app.ai.usage` ile kaydedilir.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Protocol

import anthropic
from pydantic import BaseModel

from app.core.config import Settings, get_settings
from app.utils.turkish import tr_lower

log = logging.getLogger("app.ai")

REQUEST_TIMEOUT_SEC = 30.0
MAX_TOKENS = 16000
# Sunucu tarafı ret yedeği ("fallbacks") destekleyen modeller; diğerlerinde parametre gönderilmez
_FALLBACK_BETA = "server-side-fallback-2026-07-01"
_FALLBACK_MODELS = {"claude-sonnet-5-5", "claude-opus-5-5", "claude-opus-5", "claude-fable-5-1", "claude-fable-5-2"}


class AiError(Exception):
    """Yapay zekâ çağrısı başarısız ya da cevap beklenen şemaya uymuyor."""


class AiBudgetExceeded(AiError):
    """Bu ayın yapay zekâ harcama sınırına ulaşıldı."""


class AiResult(BaseModel):
    data: dict[str, Any]
    input_tokens: int
    output_tokens: int


class AiProvider(Protocol):
    async def complete_json(self, *, system: str, user: str, schema: dict[str, Any]) -> AiResult: ...


# ------------------------------------------------------------------ şema doğrulama
_TYPES: dict[str, tuple[type, ...]] = {
    "object": (dict,),
    "array": (list,),
    "string": (str,),
    "integer": (int,),
    "number": (int, float),
    "boolean": (bool,),
    "null": (type(None),),
}


def validate_schema(value: Any, schema: dict[str, Any], path: str = "$") -> None:
    """Yapılandırılmış çıktıda kullanılan JSON şema alt kümesini doğrular; uymazsa `AiError`."""
    if "anyOf" in schema:
        errors: list[str] = []
        for branch in schema["anyOf"]:
            try:
                validate_schema(value, branch, path)
                break
            except AiError as e:
                errors.append(str(e))
        else:
            raise AiError(f"{path}: hiçbir seçeneğe uymuyor ({'; '.join(errors)})")
    types = schema.get("type")
    if types is not None:
        allowed = [types] if isinstance(types, str) else list(types)
        ok = any(
            isinstance(value, _TYPES.get(t, ())) and not (t in ("integer", "number") and isinstance(value, bool))
            for t in allowed
        )
        if not ok:
            raise AiError(f"{path}: beklenen tür {allowed}, gelen {type(value).__name__}")
    if "enum" in schema and value not in schema["enum"]:
        raise AiError(f"{path}: izin verilmeyen değer {value!r}")
    if isinstance(value, dict):
        props: dict[str, Any] = schema.get("properties", {})
        missing = [k for k in schema.get("required", []) if k not in value]
        if missing:
            raise AiError(f"{path}: eksik alanlar {missing}")
        if schema.get("additionalProperties") is False:
            extra = [k for k in value if k not in props]
            if extra:
                raise AiError(f"{path}: beklenmeyen alanlar {extra}")
        for k, v in value.items():
            if k in props:
                validate_schema(v, props[k], f"{path}.{k}")
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        for i, v in enumerate(value):
            validate_schema(v, schema["items"], f"{path}[{i}]")


# ------------------------------------------------------------------ Anthropic
class AnthropicProvider:
    def __init__(self, settings: Settings, http_client: Any | None = None) -> None:
        if not settings.anthropic_api_key:
            raise RuntimeError("ANTHROPIC_API_KEY .env içinde tanımlanmalıdır.")
        self.s = settings
        # http_client testlerde sahte taşıyıcı (httpx2.MockTransport) vermek içindir
        self.client = anthropic.AsyncAnthropic(
            api_key=settings.anthropic_api_key, timeout=REQUEST_TIMEOUT_SEC, http_client=http_client
        )

    async def complete_json(self, *, system: str, user: str, schema: dict[str, Any]) -> AiResult:
        extra: dict[str, Any] = {}
        if self.s.ai_model in _FALLBACK_MODELS:
            # Güvenlik sınıflandırıcısı reddederse API isteği aynı çağrı içinde yedek modelde tekrarlar
            extra = {"betas": [_FALLBACK_BETA], "fallbacks": "default"}
        try:
            resp = await self.client.beta.messages.create(
                model=self.s.ai_model,
                max_tokens=MAX_TOKENS,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_config={"format": {"type": "json_schema", "schema": schema}},
                **extra,
            )
        except anthropic.APIStatusError as e:
            raise AiError(f"Yapay zekâ servisi hata döndü (HTTP {e.status_code}).") from e
        except anthropic.APIConnectionError as e:  # zaman aşımı da buna dahil
            raise AiError(f"Yapay zekâ servisine ulaşılamadı ({type(e).__name__}).") from e
        except anthropic.APIError as e:  # cevap doğrulama hatası ve diğer tüm SDK hataları
            raise AiError(f"Yapay zekâ servisi beklenmeyen hata verdi ({type(e).__name__}).") from e

        if resp.stop_reason == "refusal":
            raise AiError("Yapay zekâ isteği reddetti.")
        if resp.stop_reason == "max_tokens":
            raise AiError("Yapay zekâ cevabı yarıda kesildi.")
        text = next((b.text for b in resp.content if b.type == "text"), None)
        if text is None:
            raise AiError("Yapay zekâ cevabında metin yok.")
        try:
            data = json.loads(text)
        except ValueError as e:
            raise AiError("Yapay zekâ cevabı geçerli JSON değil.") from e
        if not isinstance(data, dict):
            raise AiError("Yapay zekâ cevabı JSON nesnesi değil.")
        validate_schema(data, schema)
        return AiResult(data=data, input_tokens=resp.usage.input_tokens, output_tokens=resp.usage.output_tokens)


# ------------------------------------------------------------------ Mock
CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "Temizlik ve çöp": ("çöp", "temizlik", "konteyner", "pislik", "moloz"),
    "Yol ve kaldırım": ("yol", "çukur", "kaldırım", "asfalt"),
    "Su ve kanalizasyon": ("kanalizasyon", "rögar", "su kesinti", "su bas", "su yok"),
    "Elektrik ve aydınlatma": ("lamba", "aydınlatma", "karanlık", "elektrik"),
    "Park ve yeşil alan": ("park", "ağaç", "yeşil alan", "bahçe"),
    "Ulaşım": ("trafik", "otobüs", "durak", "otopark"),
    "Gürültü": ("gürültü", "ses"),
}
DEFAULT_CATEGORY = "Diğer"
# Kullanıcı metninde bu satırdan sonrası bağlamdır (listeler vb.); mock yalnızca öncesine bakar
CONTEXT_SEPARATOR = "\n---\n"
MOCK_CONFIDENCE = 0.9
MOCK_REPLY = "Talebinizi aldık ve ilgili birime ilettik, takip ediyoruz."
# Sahte sağlayıcı yer bilgisini tahmin edemez; bu alanlara mesajın tamamını yazmak yerine boş bırakır
MOCK_EMPTY_FIELDS = frozenset({"neighborhood", "location_text"})


def guess_category(text: str) -> str:
    low = tr_lower(text)
    for cat, words in CATEGORY_KEYWORDS.items():
        if any(w in low for w in words):
            return cat
    return DEFAULT_CATEGORY


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


class MockAiProvider:
    """Kural tabanlı sahte sağlayıcı.

    `next_response` doluysa (testler doldurur) her çağrıda o cevap döner; boşsa şemadaki alanlar
    anahtar kelimeye göre seçilen kategori ve kısa metinlerle doldurulur (kullanıcı metninde
    `CONTEXT_SEPARATOR` varsa yalnızca öncesine bakılır; "confidence" alanı 0.9, adında "reply" geçen alan
    sabit bir cevap olur). Cevap şemaya uymazsa `AiError`. Yapılan çağrılar `calls` listesine yazılır.
    """

    def __init__(self) -> None:
        self.next_response: dict[str, Any] | None = None
        self.calls: list[dict[str, Any]] = []

    async def complete_json(self, *, system: str, user: str, schema: dict[str, Any]) -> AiResult:
        self.calls.append({"system": system, "user": user, "schema": schema})
        if self.next_response is not None:
            data = dict(self.next_response)
        else:
            text = user.split(CONTEXT_SEPARATOR, 1)[0]
            data = self._fill(schema, text, guess_category(text), "")
        validate_schema(data, schema)
        return AiResult(
            data=data,
            input_tokens=_estimate_tokens(system + user),
            output_tokens=_estimate_tokens(json.dumps(data, ensure_ascii=False)),
        )

    def _fill(self, schema: dict[str, Any], user: str, category: str, key: str) -> Any:
        if "anyOf" in schema:  # ilk null olmayan seçenek
            if key in MOCK_EMPTY_FIELDS and any(b.get("type") == "null" for b in schema["anyOf"]):
                return None
            branch = next((b for b in schema["anyOf"] if b.get("type") != "null"), schema["anyOf"][0])
            return self._fill(branch, user, category, key)
        enum = schema.get("enum")
        if enum:
            if category in enum:
                return category
            return DEFAULT_CATEGORY if DEFAULT_CATEGORY in enum else enum[0]
        t = schema.get("type")
        t = t[0] if isinstance(t, list) else t
        if t == "object":
            props: dict[str, Any] = schema.get("properties", {})
            return {k: self._fill(v, user, category, k) for k, v in props.items()}
        if t == "array":
            return []
        if t == "boolean":
            return False
        if t in ("integer", "number"):
            return MOCK_CONFIDENCE if key == "confidence" else 0
        if t == "null":
            return None
        if "kategori" in key or "category" in key:
            return category
        if "reply" in key:
            return MOCK_REPLY
        return user[:200]


# ------------------------------------------------------------------ seçim
_provider: AiProvider | None = None


def make_ai_provider(s: Settings) -> AiProvider:
    """Ayarlara göre sağlayıcı kurar. AI_PROVIDER=anthropic ama anahtar boşsa (canlıda yalnızca hat mock iken
    mümkündür) sahte sağlayıcıya düşülür; asistan gerçek hatta sahte sağlayıcıyla cevap göndermez."""
    if s.ai_provider == "anthropic":
        if s.anthropic_api_key:
            return AnthropicProvider(s)
        log.warning("AI_PROVIDER=anthropic ama ANTHROPIC_API_KEY boş; sahte yapay zekâ kullanılıyor.")
    return MockAiProvider()


def get_ai_provider() -> AiProvider:
    """Servis fabrikası. Testlerde `set_ai_provider` ile değiştirilebilir."""
    global _provider
    if _provider is None:
        _provider = make_ai_provider(get_settings())
    return _provider


def set_ai_provider(p: AiProvider | None) -> None:
    global _provider
    _provider = p
