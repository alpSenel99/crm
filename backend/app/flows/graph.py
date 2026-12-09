"""Karar ağacı grafiği (React Flow nodes/edges JSON) şeması ve yayın öncesi doğrulama."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.whatsapp.payloads import (
    MAX_BUTTON_TITLE,
    MAX_INTERACTIVE_BODY,
    MAX_LIST_ROWS,
    MAX_REPLY_BUTTONS,
    MAX_ROW_DESCRIPTION,
    MAX_ROW_TITLE,
    MAX_TEXT_BODY,
)

TRIGGER = "TRIGGER"
SEND_TEXT = "SEND_TEXT"
SEND_BUTTONS = "SEND_INTERACTIVE_BUTTONS"
SEND_LIST = "SEND_LIST_MENU"
CONDITION = "CONDITION"
UPDATE_MEMBER = "UPDATE_MEMBER_FIELD"
ADD_TAG = "ADD_TAG"
NOTIFY_ADMIN = "NOTIFY_ADMIN"
HANDOFF = "HANDOFF_TO_AGENT"
END = "END"

NODE_TYPES = {
    TRIGGER,
    SEND_TEXT,
    SEND_BUTTONS,
    SEND_LIST,
    CONDITION,
    UPDATE_MEMBER,
    ADD_TAG,
    NOTIFY_ADMIN,
    HANDOFF,
    END,
}
WAITING_TYPES = {SEND_BUTTONS, SEND_LIST}
TERMINAL_TYPES = {HANDOFF, END}

NODE_LABELS_TR = {
    TRIGGER: "Tetikleyici",
    SEND_TEXT: "Metin gönder",
    SEND_BUTTONS: "Butonlu soru",
    SEND_LIST: "Liste menüsü",
    CONDITION: "Koşul",
    UPDATE_MEMBER: "Üye alanını güncelle",
    ADD_TAG: "Etiket ekle/çıkar",
    NOTIFY_ADMIN: "Yöneticiye bildir / görev ata",
    HANDOFF: "Canlı temsilciye devret",
    END: "Bitir",
}

UPDATABLE_FIELDS = {
    "membership_status",
    "district_id",
    "province_id",
    "role_title",
    "language",
    "opt_in_status",
    "opt_out_timestamp",  # bilgi amaçlı; opt_in_status=false ile birlikte otomatik yazılır
}
DYNAMIC_ROW_SOURCES = {"districts_of_member_province", "provinces"}
ADMIN_TARGETS = {"district_admin", "province_admin", "super_admin"}
OPERATORS = {"equals", "not_equals", "contains", "in", "exists", "not_exists"}
DEFAULT_HANDLE = "default"


@dataclass
class Graph:
    nodes: dict[str, dict[str, Any]]
    edges: list[dict[str, Any]]
    outgoing: dict[str, list[dict[str, Any]]] = field(default_factory=dict)

    @classmethod
    def parse(cls, raw: dict[str, Any] | None) -> Graph:
        raw = raw or {}
        nodes = {n["id"]: n for n in raw.get("nodes", []) if isinstance(n, dict) and n.get("id")}
        edges = [e for e in raw.get("edges", []) if isinstance(e, dict)]
        out: dict[str, list[dict[str, Any]]] = {}
        for e in edges:
            out.setdefault(e.get("source"), []).append(e)
        return cls(nodes, edges, out)

    @property
    def trigger(self) -> dict[str, Any] | None:
        return next((n for n in self.nodes.values() if n.get("type") == TRIGGER), None)

    def next_id(self, node_id: str, handle: str | None = None) -> str | None:
        edges = self.outgoing.get(node_id, [])
        if handle is not None:
            match = next((e for e in edges if e.get("sourceHandle") == handle), None)
            if match is None:
                match = next((e for e in edges if e.get("sourceHandle") == DEFAULT_HANDLE), None)
            return match.get("target") if match else None
        plain = [e for e in edges if not e.get("sourceHandle")] or edges
        return plain[0].get("target") if plain else None

    def next_after_reply(self, node_id: str, choice_id: str) -> str | None:
        """Soru düğümünden çıkış: önce seçilen cevabın kendi çıkışı, sonra 'diğer' çıkışı, en son düz bağlantı."""
        edges = self.outgoing.get(node_id, [])
        for wanted in (choice_id, DEFAULT_HANDLE):
            match = next((e for e in edges if e.get("sourceHandle") == wanted), None)
            if match is not None:
                return match.get("target")
        plain = [e for e in edges if not e.get("sourceHandle")]
        return plain[0].get("target") if plain else None


def _data(node: dict[str, Any]) -> dict[str, Any]:
    return node.get("data") or {}


def validate_graph(raw: dict[str, Any] | None) -> tuple[list[str], list[str]]:
    """→ (hatalar, uyarılar). Hata varsa akış yayınlanamaz."""
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(raw, dict) or not isinstance(raw.get("nodes"), list) or not isinstance(raw.get("edges"), list):
        return ["Grafik 'nodes' ve 'edges' listelerini içermelidir."], []
    ids = [n.get("id") for n in raw["nodes"] if isinstance(n, dict)]
    if len(ids) != len(set(ids)) or any(not i for i in ids):
        errors.append("Her düğümün benzersiz bir kimliği (id) olmalıdır.")
    g = Graph.parse(raw)

    triggers = [n for n in g.nodes.values() if n.get("type") == TRIGGER]
    if len(triggers) != 1:
        errors.append("Akışta tam olarak bir tetikleyici (TRIGGER) düğümü olmalıdır.")

    for e in g.edges:
        if e.get("source") not in g.nodes or e.get("target") not in g.nodes:
            errors.append(f"Bağlantı '{e.get('id')}' var olmayan bir düğüme işaret ediyor.")

    for nid, node in g.nodes.items():
        ntype = node.get("type")
        label = _data(node).get("label") or nid
        where = f"'{label}'"
        if ntype not in NODE_TYPES:
            errors.append(f"{where}: bilinmeyen düğüm tipi '{ntype}'.")
            continue
        out = g.outgoing.get(nid, [])
        if ntype == CONDITION:
            _validate_condition(node, out, where, errors)
        elif ntype in TERMINAL_TYPES:
            if out:
                errors.append(f"{where}: {NODE_LABELS_TR[ntype]} düğümünden sonra bağlantı olamaz.")
        elif ntype in WAITING_TYPES:
            _validate_answer_exits(_data(node), out, where, errors)
        elif len(out) > 1:
            errors.append(f"{where}: bu düğümden yalnızca bir çıkış bağlantısı olabilir.")
        if ntype in WAITING_TYPES and not out:
            warnings.append(f"{where}: yanıt sonrası bağlantı yok; akış yanıt alınınca biter.")
        _validate_node(ntype, _data(node), where, errors)

    if triggers and not errors:
        reachable = _reachable(g, triggers[0]["id"])
        for nid in g.nodes.keys() - reachable:
            warnings.append(f"'{_data(g.nodes[nid]).get('label') or nid}' düğümüne tetikleyiciden ulaşılamıyor.")
        cycle = _input_free_cycle(g)
        if cycle:
            errors.append("Kullanıcı yanıtı beklemeyen bir döngü var (sonsuz döngü riski): " + " → ".join(cycle) + ".")
    return errors, warnings


def _validate_condition(node: dict, out: list[dict], where: str, errors: list[str]) -> None:
    d = _data(node)
    if not d.get("subject"):
        errors.append(f"{where}: koşulun neyi kontrol edeceği (subject) belirtilmelidir.")
    branches = d.get("branches") or []
    if not branches:
        errors.append(f"{where}: koşulda en az bir dal olmalıdır.")
    handles = {b.get("handle") for b in branches}
    for b in branches:
        if not b.get("handle"):
            errors.append(f"{where}: her dalın bir tutamacı (handle) olmalıdır.")
        if b.get("operator", "equals") not in OPERATORS:
            errors.append(f"{where}: bilinmeyen operatör '{b.get('operator')}'.")
    for e in out:
        h = e.get("sourceHandle")
        if h not in handles and h != DEFAULT_HANDLE:
            errors.append(f"{where}: '{h}' çıkışı koşul dallarında tanımlı değil.")


def _answer_ids(d: dict[str, Any]) -> set[str] | None:
    """Sorunun sabit cevap kimlikleri; dinamik listede (il/ilçe) önceden bilinmez → None."""
    if d.get("dynamic_rows"):
        return None
    if d.get("buttons") is not None:
        return {str(b.get("id")) for b in d.get("buttons") or []}
    return {str(r.get("id")) for s in d.get("sections") or [] for r in s.get("rows") or []}


def _validate_answer_exits(d: dict[str, Any], out: list[dict], where: str, errors: list[str]) -> None:
    """Soru düğümü: her cevaba ayrı çıkış, bir 'diğer' çıkışı ya da tek düz bağlantı olabilir."""
    plain = [e for e in out if not e.get("sourceHandle")]
    handled = [e.get("sourceHandle") for e in out if e.get("sourceHandle")]
    if len(plain) > 1 or (plain and handled):
        errors.append(f"{where}: soru düğümünden ya tek bağlantı ya da cevap başına bağlantı çıkabilir.")
    if len(handled) != len(set(handled)):
        errors.append(f"{where}: aynı cevaptan birden fazla bağlantı çıkamaz.")
    ids = _answer_ids(d)
    for h in handled:
        if h == DEFAULT_HANDLE:
            continue
        if ids is None:
            errors.append(f"{where}: otomatik listede cevap başına bağlantı kurulamaz; 'Diğer' çıkışını kullanın.")
        elif h not in ids:
            errors.append(f"{where}: '{h}' çıkışı sorunun cevapları arasında yok.")


def _validate_node(ntype: str, d: dict[str, Any], where: str, errors: list[str]) -> None:
    if ntype == SEND_TEXT:
        text = d.get("text") or ""
        if not text.strip() or len(text) > MAX_TEXT_BODY:
            errors.append(f"{where}: metin 1-{MAX_TEXT_BODY} karakter olmalıdır.")
    elif ntype == SEND_BUTTONS:
        _check_body(d, where, errors)
        buttons = d.get("buttons") or []
        if not 1 <= len(buttons) <= MAX_REPLY_BUTTONS:
            errors.append(f"{where}: 1 ile {MAX_REPLY_BUTTONS} arasında buton olmalıdır.")
        if len({b.get("id") for b in buttons}) != len(buttons):
            errors.append(f"{where}: buton kimlikleri benzersiz olmalıdır.")
        for b in buttons:
            if not b.get("id") or not b.get("title") or len(b["title"]) > MAX_BUTTON_TITLE:
                errors.append(f"{where}: buton başlığı 1-{MAX_BUTTON_TITLE} karakter olmalıdır: '{b.get('title')}'.")
    elif ntype == SEND_LIST:
        _check_body(d, where, errors)
        if not d.get("button") or len(d["button"]) > MAX_BUTTON_TITLE:
            errors.append(f"{where}: liste butonu etiketi 1-{MAX_BUTTON_TITLE} karakter olmalıdır.")
        if d.get("dynamic_rows"):
            if d["dynamic_rows"] not in DYNAMIC_ROW_SOURCES:
                errors.append(f"{where}: bilinmeyen dinamik liste kaynağı '{d['dynamic_rows']}'.")
        else:
            rows = [r for s in d.get("sections") or [] for r in s.get("rows") or []]
            if not 1 <= len(rows) <= MAX_LIST_ROWS:
                errors.append(f"{where}: liste 1 ile {MAX_LIST_ROWS} satır içermelidir.")
            if len({r.get("id") for r in rows}) != len(rows):
                errors.append(f"{where}: satır kimlikleri benzersiz olmalıdır.")
            for r in rows:
                if not r.get("id") or not r.get("title") or len(r["title"]) > MAX_ROW_TITLE:
                    errors.append(f"{where}: satır başlığı 1-{MAX_ROW_TITLE} karakter olmalıdır: '{r.get('title')}'.")
                if r.get("description") and len(r["description"]) > MAX_ROW_DESCRIPTION:
                    errors.append(f"{where}: satır açıklaması en fazla {MAX_ROW_DESCRIPTION} karakter olabilir.")
    elif ntype == UPDATE_MEMBER:
        updates = d.get("updates") or {}
        if not updates:
            errors.append(f"{where}: güncellenecek alan seçilmelidir.")
        for key in updates:
            if key not in UPDATABLE_FIELDS:
                errors.append(f"{where}: '{key}' alanı akıştan güncellenemez.")
    elif ntype == ADD_TAG:
        if not (d.get("tags") or d.get("remove_tags") or d.get("add_interest_from") or d.get("attendance")):
            errors.append(f"{where}: eklenecek/çıkarılacak etiket belirtilmelidir.")
        if d.get("attendance") and d["attendance"] not in ("GOING", "NOT_GOING"):
            errors.append(f"{where}: katılım değeri GOING veya NOT_GOING olmalıdır.")
    elif ntype in (NOTIFY_ADMIN, HANDOFF):
        target = d.get("target") or d.get("assign_to") or "district_admin"
        if target not in ADMIN_TARGETS:
            errors.append(f"{where}: bildirim hedefi {', '.join(sorted(ADMIN_TARGETS))} olmalıdır.")
        if ntype == NOTIFY_ADMIN and not d.get("title"):
            errors.append(f"{where}: bildirim başlığı gereklidir.")


def _check_body(d: dict[str, Any], where: str, errors: list[str]) -> None:
    body = d.get("body") or ""
    if not body.strip() or len(body) > MAX_INTERACTIVE_BODY:
        errors.append(f"{where}: soru metni 1-{MAX_INTERACTIVE_BODY} karakter olmalıdır.")


def _reachable(g: Graph, start: str) -> set[str]:
    seen, stack = set(), [start]
    while stack:
        nid = stack.pop()
        if nid in seen or nid not in g.nodes:
            continue
        seen.add(nid)
        stack.extend(e.get("target") for e in g.outgoing.get(nid, []))
    return seen


def _input_free_cycle(g: Graph) -> list[str] | None:
    """Kullanıcı girdisi beklemeyen düğümlerden oluşan döngüyü bulur (bekleyen düğümler döngüyü kırar)."""
    color: dict[str, int] = {}
    path: list[str] = []

    def visit(nid: str) -> list[str] | None:
        if g.nodes.get(nid, {}).get("type") in WAITING_TYPES:
            return None
        color[nid] = 1
        path.append(nid)
        for e in g.outgoing.get(nid, []):
            t = e.get("target")
            if t not in g.nodes:
                continue
            if color.get(t) == 1:
                return [*path[path.index(t) :], t]
            if color.get(t) is None:
                found = visit(t)
                if found:
                    return found
        color[nid] = 2
        path.pop()
        return None

    for nid in g.nodes:
        if color.get(nid) is None:
            found = visit(nid)
            if found:
                return [_data(g.nodes[x]).get("label") or x for x in found]
    return None
