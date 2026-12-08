"""Üye içe aktarma (CSV/XLSX) ve dışa aktarma.

İçe aktarma kuralları:
- Başlıklar Türkçe/İngilizce takma adlarla eşleşir (ör. "Ad Soyad", "AD_SOYAD", "isim" → full_name)
- Telefon normalize edilir; dosya içi mükerrer ve sistemde kayıtlı numaralar raporlanır
- on_duplicate="skip": mevcut üyeye dokunulmaz; "update": boş olmayan alanlar güncellenir
- Rıza: dosyada "evet" ise opt-in + değişmez rıza kaydı. Daha önce rızasını GERİ ALMIŞ bir kişi
  içe aktarma ile tekrar opt-in yapılmaz (rıza geri alımı yalnızca kişinin kendisinden gelebilir).
  Dosyada "hayır" yazması mevcut rızayı kaldırmaz.
"""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any, Literal

from openpyxl import Workbook, load_workbook
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import District, ImportJob, Member, Province, User
from app.models.enums import ImportJobStatus, MembershipStatus, UserRole
from app.rbac.scoping import region_contains
from app.services.members import set_consent
from app.utils.phone import normalize_phone
from app.utils.turkish import search_key, slugify, tr_lower

HEADER_ALIASES: dict[str, set[str]] = {
    "full_name": {"ad_soyad", "adi_soyadi", "ad_soyadi", "isim", "isim_soyisim", "adsoyad", "full_name", "uye_adi"},
    "phone": {"telefon", "tel", "gsm", "cep", "cep_telefonu", "telefon_no", "telefon_numarasi", "phone"},
    "province": {"il", "sehir", "province"},
    "district": {"ilce", "district"},
    "membership_no": {"uye_no", "uyelik_no", "uye_numarasi", "uyelik_numarasi", "membership_no"},
    "membership_date": {"uyelik_tarihi", "kayit_tarihi", "membership_date"},
    "membership_status": {"uyelik_durumu", "durum", "membership_status"},
    "role_title": {"gorev", "gorevi", "unvan", "role_title"},
    "interests": {"ilgi_alanlari", "ilgi_alani", "interests"},
    "tags": {"etiketler", "etiket", "tags"},
    "opt_in": {"acik_riza", "riza", "whatsapp_izni", "izin", "opt_in", "whatsapp_riza"},
    "language": {"dil", "language"},
}
EXPORT_HEADERS = [
    ("full_name", "ad_soyad"),
    ("phone", "telefon"),
    ("province", "il"),
    ("district", "ilce"),
    ("membership_no", "uye_no"),
    ("membership_date", "uyelik_tarihi"),
    ("membership_status", "uyelik_durumu"),
    ("role_title", "gorev"),
    ("interests", "ilgi_alanlari"),
    ("tags", "etiketler"),
    ("opt_in", "acik_riza"),
    ("language", "dil"),
]
STATUS_ALIASES = {
    "aktif": MembershipStatus.ACTIVE,
    "active": MembershipStatus.ACTIVE,
    "pasif": MembershipStatus.PASSIVE,
    "passive": MembershipStatus.PASSIVE,
    "aday": MembershipStatus.PROSPECT,
    "prospect": MembershipStatus.PROSPECT,
}
STATUS_EXPORT = {MembershipStatus.ACTIVE: "aktif", MembershipStatus.PASSIVE: "pasif", MembershipStatus.PROSPECT: "aday"}
TRUE_VALUES = {"evet", "e", "1", "true", "x", "var", "yes", "y", "onaylı", "onayli"}
FALSE_VALUES = {"hayır", "hayir", "h", "0", "false", "yok", "no", "n", ""}
LIST_SPLIT = re.compile(r"[;,|]")


class ImportFileError(ValueError):
    pass


# ------------------------------------------------------------------ dosya okuma
def _canonical_header(h: Any) -> str | None:
    key = slugify(str(h or "")).replace("-", "_")
    for canonical, aliases in HEADER_ALIASES.items():
        if key in aliases:
            return canonical
    return None


def _decode_csv(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp1254"):  # cp1254: Türkçe Windows Excel'in eski CSV kodlaması
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ImportFileError("Dosya kodlaması okunamadı. Lütfen UTF-8 olarak kaydedin.")


def read_table(data: bytes) -> tuple[list[str | None], Iterator[list[Any]]]:
    if data[:4] == b"PK\x03\x04":  # XLSX (zip)
        try:
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception as e:  # noqa: BLE001
            raise ImportFileError("Excel dosyası açılamadı.") from e
        ws = wb.worksheets[0]
        rows = ws.iter_rows(values_only=True)
        header = next(rows, None)
        if header is None:
            raise ImportFileError("Dosya boş.")
        return [_canonical_header(h) for h in header], (list(r) for r in rows)

    text = _decode_csv(data)
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
        dialect.delimiter = ";" if sample.count(";") > sample.count(",") else ","
    reader = csv.reader(io.StringIO(text), dialect)
    header = next(reader, None)
    if header is None:
        raise ImportFileError("Dosya boş.")
    return [_canonical_header(h) for h in header], (list(r) for r in reader)


# ------------------------------------------------------------------ hücre çözümleme
def _str(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def parse_bool(v: Any) -> bool:
    s = tr_lower(_str(v))
    if s in TRUE_VALUES:
        return True
    if s in FALSE_VALUES:
        return False
    raise ValueError(f"'{v}' evet/hayır olarak anlaşılamadı")


def parse_date(v: Any) -> date | None:
    if v in (None, ""):
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = _str(v)
    for fmt in ("%d.%m.%Y", "%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d.%m.%y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"'{s}' tarih olarak anlaşılamadı (GG.AA.YYYY)")


def parse_list(v: Any) -> list[str]:
    out: list[str] = []
    for part in LIST_SPLIT.split(_str(v)):
        part = part.strip()
        if part and part not in out:
            out.append(part)
    return out


# ------------------------------------------------------------------ bölge çözümleme
class RegionIndex:
    def __init__(self, provinces: list[Province], districts: list[District]) -> None:
        self.prov_by_key = {search_key(p.name): p.id for p in provinces}
        self.prov_by_key.update({str(p.id): p.id for p in provinces})  # plaka kodu da kabul
        self.dist_by_key: dict[tuple[int, str], int] = {}
        self.dist_by_name: dict[str, list[tuple[int, int]]] = {}
        for d in districts:
            k = search_key(d.name)
            self.dist_by_key[(d.province_id, k)] = d.id
            self.dist_by_name.setdefault(k, []).append((d.province_id, d.id))

    def resolve(self, province: str, district: str) -> tuple[int | None, int | None]:
        prov_id = None
        if province:
            prov_id = self.prov_by_key.get(search_key(province).lstrip("0") or "0") or self.prov_by_key.get(
                search_key(province)
            )
            if prov_id is None:
                raise ValueError(f"'{province}' adında il bulunamadı")
        if not district:
            return prov_id, None
        key = search_key(district)
        if prov_id is not None:
            dist_id = self.dist_by_key.get((prov_id, key))
            if dist_id is None:
                raise ValueError(f"'{district}' ilçesi '{province}' iline ait değil")
            return prov_id, dist_id
        matches = self.dist_by_name.get(key, [])
        if len(matches) == 1:
            return matches[0]
        if not matches:
            raise ValueError(f"'{district}' adında ilçe bulunamadı")
        raise ValueError(f"'{district}' birden fazla ilde var; il sütununu doldurun")


# ------------------------------------------------------------------ içe aktarma
@dataclass
class ImportOptions:
    on_duplicate: Literal["skip", "update"] = "skip"
    default_province_id: int | None = None
    default_district_id: int | None = None


@dataclass
class _Row:
    number: int
    raw: dict[str, str]
    values: dict[str, Any] = field(default_factory=dict)


def _record_error(job: ImportJob, row: _Row, kind: str, message: str) -> None:
    job.error_rows = [*job.error_rows, {"row": row.number, "type": kind, "error": message, "values": row.raw}]


async def import_members(db: AsyncSession, user: User, data: bytes, filename: str, opts: ImportOptions) -> ImportJob:
    s = get_settings()
    if len(data) > s.import_max_bytes:
        raise ImportFileError(f"Dosya en fazla {s.import_max_bytes // 1048576} MB olabilir.")
    headers, rows_iter = read_table(data)
    if "full_name" not in headers or "phone" not in headers:
        raise ImportFileError("Dosyada en az 'ad_soyad' ve 'telefon' sütunları bulunmalıdır.")

    region = RegionIndex(
        list((await db.execute(select(Province))).scalars()), list((await db.execute(select(District))).scalars())
    )

    job = ImportJob(
        filename=filename[:255],
        status=ImportJobStatus.RUNNING,
        province_id=user.province_id,
        district_id=user.district_id,
        created_by=user.id,
        error_rows=[],
    )
    db.add(job)
    await db.flush()

    # 1) Tüm satırları oku ve doğrula
    parsed: list[_Row] = []
    for idx, cells in enumerate(rows_iter, start=2):  # 1. satır başlık
        if all(_str(c) == "" for c in cells):
            continue
        if len(parsed) >= s.import_max_rows:
            raise ImportFileError(f"Bir dosyada en fazla {s.import_max_rows} satır olabilir.")
        raw = {h: _str(cells[i]) for i, h in enumerate(headers) if h and i < len(cells)}
        row = _Row(number=idx, raw=raw)
        parsed.append(row)
        try:
            row.values = _validate_row(raw, cells, headers, region, user, opts)
        except ValueError as e:
            row.values = {}
            _record_error(job, row, "invalid", str(e))

    job.total_rows = len(parsed)
    valid = [r for r in parsed if r.values]
    job.failed = len(parsed) - len(valid)

    # 2) Dosya içi mükerrer telefonlar: ilk görülen işlenir
    seen: dict[str, int] = {}
    unique: list[_Row] = []
    for r in valid:
        phone = r.values["phone"]
        if phone in seen:
            job.duplicates += 1
            _record_error(job, r, "duplicate_in_file", f"Telefon dosyada {seen[phone]}. satırda da var")
        else:
            seen[phone] = r.number
            unique.append(r)

    # 3) Sistemde kayıtlı olanları bul (1000'lik gruplar)
    existing: dict[str, Member] = {}
    phones = list(seen)
    for i in range(0, len(phones), 1000):
        chunk = phones[i : i + 1000]
        for m in (await db.execute(select(Member).where(Member.phone.in_(chunk)))).scalars():
            existing[m.phone] = m  # type: ignore[index]
    nos = [r.values["membership_no"] for r in unique if r.values.get("membership_no")]
    taken_nos: dict[str, str | None] = {}
    for i in range(0, len(nos), 1000):
        for no, phone in await db.execute(
            select(Member.membership_no, Member.phone).where(Member.membership_no.in_(nos[i : i + 1000]))
        ):
            taken_nos[no] = phone

    # 4) Yaz
    for n, r in enumerate(unique, start=1):
        v = r.values
        no = v.get("membership_no")
        if no and no in taken_nos and taken_nos[no] != v["phone"]:
            job.failed += 1
            _record_error(job, r, "invalid", f"Üyelik numarası '{no}' başka bir üyede kayıtlı")
            continue
        if no:
            taken_nos[no] = v["phone"]

        member = existing.get(v["phone"])
        if member is not None:
            await _handle_existing(db, job, r, member, user, opts)
        else:
            member = Member(
                full_name=v["full_name"],
                search_key=search_key(v["full_name"]),
                phone=v["phone"],
                province_id=v["province_id"],
                district_id=v["district_id"],
                membership_status=v.get("membership_status") or MembershipStatus.ACTIVE,
                membership_no=no,
                membership_date=v.get("membership_date"),
                role_title=v.get("role_title"),
                interests=v.get("interests", []),
                tags=v.get("tags", []),
                language=v.get("language") or "tr",
                created_by=user.id,
            )
            db.add(member)
            await db.flush()
            if v.get("opt_in"):
                set_consent(
                    db,
                    member,
                    True,
                    source="import",
                    evidence={"import_job_id": str(job.id), "row": r.number, "filename": job.filename},
                )
            job.inserted += 1
        if n % 500 == 0:
            await db.flush()

    job.status = ImportJobStatus.COMPLETED
    job.finished_at = datetime.now(UTC)
    await db.flush()
    return job


def _validate_row(
    raw: dict[str, str],
    cells: list[Any],
    headers: list[str | None],
    region: RegionIndex,
    user: User,
    opts: ImportOptions,
) -> dict[str, Any]:
    errors: list[str] = []
    cell = {h: cells[i] for i, h in enumerate(headers) if h and i < len(cells)}
    out: dict[str, Any] = {}

    name = raw.get("full_name", "")
    if len(name) < 2:
        errors.append("Ad soyad boş veya çok kısa")
    out["full_name"] = " ".join(name.split())

    phone = normalize_phone(cell.get("phone"))
    if phone is None:
        errors.append(f"Geçersiz telefon: '{raw.get('phone', '')}'")
    out["phone"] = phone

    try:
        prov_id, dist_id = region.resolve(raw.get("province", ""), raw.get("district", ""))
    except ValueError as e:
        errors.append(str(e))
        prov_id = dist_id = None
    else:
        if prov_id is None and dist_id is None:
            prov_id, dist_id = opts.default_province_id, opts.default_district_id
        if user.role == UserRole.DISTRICT_ADMIN and dist_id is None and prov_id in (None, user.province_id):
            prov_id, dist_id = user.province_id, user.district_id
        if user.role == UserRole.PROVINCE_ADMIN and prov_id is None:
            prov_id = user.province_id
        if not region_contains(user, prov_id, dist_id):
            errors.append("Satırdaki il/ilçe yetki alanınızın dışında")
    out["province_id"], out["district_id"] = prov_id, dist_id

    if raw.get("membership_no"):
        out["membership_no"] = raw["membership_no"][:50]
    try:
        out["membership_date"] = parse_date(cell.get("membership_date"))
    except ValueError as e:
        errors.append(str(e))
    if raw.get("membership_status"):
        st = STATUS_ALIASES.get(search_key(raw["membership_status"]))
        if st is None:
            errors.append(f"Üyelik durumu '{raw['membership_status']}' anlaşılamadı (aktif/pasif/aday)")
        out["membership_status"] = st
    if raw.get("role_title"):
        out["role_title"] = raw["role_title"][:100]
    out["interests"] = parse_list(raw.get("interests"))
    out["tags"] = parse_list(raw.get("tags"))
    if raw.get("language"):
        out["language"] = raw["language"].lower()[:10]
    try:
        out["opt_in"] = parse_bool(raw.get("opt_in", ""))
    except ValueError as e:
        errors.append(f"Açık rıza: {e}")

    if errors:
        raise ValueError("; ".join(errors))
    return out


async def _handle_existing(
    db: AsyncSession, job: ImportJob, row: _Row, member: Member, user: User, opts: ImportOptions
) -> None:
    v = row.values
    if member.is_deleted:
        job.duplicates += 1
        _record_error(job, row, "deleted", "Bu numara silinmiş bir üyeye ait; içe aktarılmadı")
        return
    if opts.on_duplicate == "skip":
        job.duplicates += 1
        _record_error(job, row, "duplicate_existing", "Telefon sistemde kayıtlı; atlandı")
        return
    if not region_contains(user, member.province_id, member.district_id) and user.role != UserRole.SUPER_ADMIN:
        job.failed += 1
        _record_error(job, row, "invalid", "Kayıtlı üye yetki alanınız dışında; güncellenmedi")
        return

    member.full_name = v["full_name"]
    member.search_key = search_key(v["full_name"])
    if v["district_id"] or v["province_id"]:
        member.province_id, member.district_id = v["province_id"], v["district_id"]
    for f in ("membership_no", "membership_date", "role_title", "membership_status", "language"):
        if v.get(f):
            setattr(member, f, v[f])
    if v.get("interests"):
        member.interests = sorted(set(member.interests) | set(v["interests"]))
    if v.get("tags"):
        member.tags = sorted(set(member.tags) | set(v["tags"]))
    if v.get("opt_in") and not member.opt_in_status:
        if member.opt_out_timestamp is not None:
            _record_error(
                job, row, "warning", "Kişi daha önce rızasını geri almış; içe aktarma ile yeniden rıza verilmedi"
            )
        else:
            set_consent(
                db,
                member,
                True,
                source="import",
                evidence={"import_job_id": str(job.id), "row": row.number, "filename": job.filename},
            )
    job.updated += 1


# ------------------------------------------------------------------ dışa aktarma
def _safe_cell(v: Any) -> Any:
    """CSV/Excel formül enjeksiyonuna karşı: = + - @ ile başlayan metinlerin başına ' eklenir."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


def member_row(m: Member) -> list[Any]:
    return [
        _safe_cell(v)
        for v in (
            m.full_name,
            m.phone,
            m.province.name if m.province else "",
            m.district.name if m.district else "",
            m.membership_no or "",
            m.membership_date.strftime("%d.%m.%Y") if m.membership_date else "",
            STATUS_EXPORT.get(m.membership_status, ""),
            m.role_title or "",
            "; ".join(m.interests or []),
            "; ".join(m.tags or []),
            "evet" if m.opt_in_status else "hayır",
            m.language,
        )
    ]


def export_csv(members: list[Member]) -> bytes:
    buf = io.StringIO()
    # Türkçe Excel ";" ayırıcı ve BOM ile Türkçe karakterleri doğru açar
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow([h for _, h in EXPORT_HEADERS])
    for m in members:
        w.writerow(member_row(m))
    return buf.getvalue().encode("utf-8-sig")


def export_xlsx(members: list[Member]) -> bytes:
    wb = Workbook(write_only=True)
    ws = wb.create_sheet("Üyeler")
    ws.append([h for _, h in EXPORT_HEADERS])
    for m in members:
        ws.append(member_row(m))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def import_template_csv() -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow([h for _, h in EXPORT_HEADERS])
    w.writerow(
        [
            "Ayşe Yılmaz",
            "0555 111 22 33",
            "İstanbul",
            "Kadıköy",
            "TR-34-000123",
            "15.03.2024",
            "aktif",
            "Mahalle Temsilcisi",
            "gençlik; eğitim",
            "gonullu",
            "evet",
            "tr",
        ]
    )
    return buf.getvalue().encode("utf-8-sig")


def errors_csv(job: ImportJob) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    value_cols = [h for _, h in EXPORT_HEADERS]
    w.writerow(["satir", "tur", "hata", *value_cols])
    canonical = [c for c, _ in EXPORT_HEADERS]
    for e in job.error_rows:
        vals = e.get("values") or {}
        w.writerow([e.get("row"), e.get("type"), e.get("error"), *(_safe_cell(vals.get(c, "")) for c in canonical)])
    return buf.getvalue().encode("utf-8-sig")
