"""Karar ağacı motoru.

Gelen her mesajda (webhook → `on_inbound`):
  1. Sistem akışları (ör. global DURDUR/BAŞLAT) her durumda önce değerlendirilir — KVKK gereği rıza geri
     alımı, konuşma bir temsilcideyken veya başka bir akış yanıt beklerken de çalışmalıdır.
  2. Yanıt bekleyen (WAITING_INPUT) bir akış oturumu varsa, mesaj o soruya yanıt olarak işlenir. Vatandaş
     "görevli" yazdıysa oturum iptal edilir ve mesaj akışa verilmez (görevliye aktarmayı asistan yapar).
  3. Konuşma temsilciye devredilmişse (bot_active=false) yeni akış başlatılmaz.
  4. Aktif akışlar öncelik sırasıyla tetikleyicileriyle (anahtar kelime / buton / şablon) eşleştirilir.

Motor, yalnızca yayınlanmış grafiği (`published_graph`) çalıştırır; oturum başladığı sürümde kalır.
Motor hataları webhook'u düşürmez: savepoint geri alınır, oturum FAILED olur, hata loglanır.
"""

from __future__ import annotations

import logging
import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.flows import graph as G
from app.models import (
    Campaign,
    Conversation,
    District,
    EventAttendance,
    Flow,
    FlowRun,
    Member,
    Message,
    Notification,
    Province,
    Task,
    User,
    VolunteerApplication,
)
from app.models.enums import (
    AttendanceStatus,
    ConversationStatus,
    FlowRunStatus,
    MembershipStatus,
    MessageType,
    UserRole,
    VolunteerApplicationStatus,
)
from app.services import messaging
from app.services.members import set_consent
from app.services.webhook import InboundEvent
from app.utils.turkish import tr_lower, tr_sort_key
from app.whatsapp import payloads
from app.whatsapp.client import WhatsAppClient, get_whatsapp_client
from app.whatsapp.errors import WhatsAppError

log = logging.getLogger("app.flows")

ACTIVE = (FlowRunStatus.RUNNING, FlowRunStatus.WAITING_INPUT)
MAX_RETRIES = 2
PAGE_SIZE = 9  # 10 satır sınırı: 9 seçenek + "Diğer seçenekler"
MORE_PREFIX = "__more__:"
# Vatandaş bu kelimeyi yazınca konuşma görevliye aktarılır (asistan); bekleyen akış sorusu iptal edilir
HANDOFF_KEYWORD = "görevli"
_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)
_SPACES = re.compile(r"\s+")
_VAR = re.compile(r"\{\{\s*([\w.]+)\s*\}\}")


class FlowError(Exception):
    pass


def normalize(text: str | None) -> str:
    return _SPACES.sub(" ", _PUNCT.sub(" ", tr_lower(text or ""))).strip()


# ================================================================== giriş noktası
async def on_inbound(db: AsyncSession, event: InboundEvent) -> None:
    """Bir akış başlar ya da devam ederse olay `handled_by_flow` olarak işaretlenir; işaretsiz metin/medya
    mesajları yapay zekâ asistanına gider. Akış hata verirse olay işaretsiz kalır."""
    try:
        async with db.begin_nested():
            run = await Engine(db, get_whatsapp_client()).handle(event)
        event.handled_by_flow = run is not None
    except Exception:  # noqa: BLE001 — akış hatası mesajın kaydedilmesini engellememeli
        log.exception("Karar ağacı işlenemedi (member=%s)", event.member_id)


async def region_admins(
    db: AsyncSession, province_id: int | None, district_id: int | None, target: str = "district_admin"
) -> list[User]:
    """Hedef rol → bölgedeki aktif yöneticiler; yoksa bir üst kademe."""
    chain = {
        "district_admin": ["district", "province", "super"],
        "province_admin": ["province", "super"],
        "super_admin": ["super"],
    }[target if target in G.ADMIN_TARGETS else "district_admin"]
    for level in chain:
        stmt = select(User).where(User.is_active.is_(True))
        if level == "district":
            if district_id is None:
                continue
            stmt = stmt.where(User.role == UserRole.DISTRICT_ADMIN, User.district_id == district_id)
        elif level == "province":
            if province_id is None:
                continue
            stmt = stmt.where(User.role == UserRole.PROVINCE_ADMIN, User.province_id == province_id)
        else:
            stmt = stmt.where(User.role == UserRole.SUPER_ADMIN)
        users = list((await db.execute(stmt.order_by(User.created_at))).scalars())
        if users:
            return users
    return []


async def expire_runs(db: AsyncSession, now: datetime) -> int:
    res = await db.execute(
        update(FlowRun)
        .where(FlowRun.status.in_(ACTIVE), FlowRun.expires_at.is_not(None), FlowRun.expires_at < now)
        .values(status=FlowRunStatus.EXPIRED)
    )
    return res.rowcount or 0


# ================================================================== motor
class Engine:
    def __init__(self, db: AsyncSession, client: WhatsAppClient, now: datetime | None = None) -> None:
        self.db = db
        self.client = client
        self.now = now or datetime.now(UTC)
        self.s = get_settings()

    # ------------------------------------------------------------ yönlendirme
    async def handle(self, event: InboundEvent) -> FlowRun | None:
        member = await self.db.get(Member, event.member_id)
        conv = await self.db.get(Conversation, event.conversation_id)
        if member is None or conv is None or member.is_deleted:
            return None
        origin = await self._origin(event)
        flows = (
            (
                await self.db.execute(
                    select(Flow)
                    .where(Flow.is_active.is_(True), Flow.published_graph.is_not(None))
                    .order_by(Flow.priority, Flow.created_at)
                )
            )
            .scalars()
            .all()
        )

        for f in flows:
            if f.is_system and self._matches(f, event, origin):
                await self._cancel_active(member.id, reason=f"system:{f.key}")
                return await self.start(f, member, conv, event, origin)

        run = (
            await self.db.execute(
                select(FlowRun)
                .where(FlowRun.member_id == member.id, FlowRun.status == FlowRunStatus.WAITING_INPUT)
                .order_by(FlowRun.updated_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if run is not None:
            if event.type == MessageType.TEXT and normalize(event.text) == HANDOFF_KEYWORD:
                # "İstediğiniz an görevli yazabilirsiniz": akış sorusuna cevap sayılmaz, asistana gider
                await self._cancel_active(member.id, reason=f"handoff:{HANDOFF_KEYWORD}")
                return None
            if run.expires_at is not None and run.expires_at < self.now:
                run.status = FlowRunStatus.EXPIRED
            else:
                return await self.resume(run, member, conv, event)

        if not conv.bot_active:
            return None
        for f in flows:
            if not f.is_system and self._matches(f, event, origin):
                return await self.start(f, member, conv, event, origin)
        return None

    async def _origin(self, event: InboundEvent) -> dict[str, Any]:
        """Yanıt verilen giden mesajın şablonu ve (varsa) kampanyanın etkinliği."""
        if not event.context_wamid:
            return {}
        msg = (await self.db.execute(select(Message).where(Message.wamid == event.context_wamid))).scalar()
        if msg is None:
            return {}
        out: dict[str, Any] = {"template": (msg.content or {}).get("template")}
        if msg.campaign_id:
            c = await self.db.get(Campaign, msg.campaign_id)
            if c is not None:
                out["campaign_id"] = str(c.id)
                if c.event_id:
                    out["event_id"] = str(c.event_id)
        return out

    def _matches(self, f: Flow, event: InboundEvent, origin: dict[str, Any]) -> bool:
        cfg = f.trigger_config or {}
        is_button = event.type in (MessageType.BUTTON_REPLY, MessageType.LIST_REPLY)
        if is_button and cfg.get("button_payloads"):
            wanted = {normalize(p) for p in cfg["button_payloads"]}
            got = {normalize(event.reply_id), normalize(event.text)} - {""}
            if wanted & got:
                tpl = cfg.get("template_names")
                if not tpl or not origin.get("template") or origin["template"] in tpl:
                    return True
        keywords = cfg.get("keywords") or []
        if keywords and event.text:
            text = normalize(event.text)
            if cfg.get("match", "exact_normalized") == "contains_normalized":
                padded = f" {text} "
                return any(f" {normalize(k)} " in padded for k in keywords if normalize(k))
            return text in {normalize(k) for k in keywords}
        return False

    async def _cancel_active(self, member_id: uuid.UUID, reason: str) -> None:
        runs = (
            await self.db.execute(select(FlowRun).where(FlowRun.member_id == member_id, FlowRun.status.in_(ACTIVE)))
        ).scalars()
        for r in runs:
            r.status = FlowRunStatus.EXPIRED
            r.context = {**r.context, "_cancelled_by": reason}

    # ------------------------------------------------------------ yaşam döngüsü
    async def start(
        self, f: Flow, member: Member, conv: Conversation, event: InboundEvent, origin: dict[str, Any]
    ) -> FlowRun:
        g = G.Graph.parse(f.published_graph)
        trigger = g.trigger
        if trigger is None:
            raise FlowError(f"'{f.name}' akışında tetikleyici yok.")
        run = FlowRun(
            flow_id=f.id,
            flow_version=f.published_version,
            member_id=member.id,
            conversation_id=conv.id,
            current_node_id=trigger["id"],
            status=FlowRunStatus.RUNNING,
            context={
                "flow_key": f.key,
                "trigger": {"text": event.text, "reply_id": event.reply_id, "message_id": str(event.message_id)},
                **{k: v for k, v in origin.items() if v},
            },
            expires_at=self.now + timedelta(hours=self.s.flow_run_ttl_hours),
        )
        self.db.add(run)
        await self.db.flush()
        reply = {"id": event.reply_id, "text": event.text}
        await self._advance(run, g, member, conv, g.next_id(trigger["id"]), reply)
        return run

    async def resume(self, run: FlowRun, member: Member, conv: Conversation, event: InboundEvent) -> FlowRun:
        f = await self.db.get(Flow, run.flow_id)
        g = G.Graph.parse(f.published_graph if f else None)
        node = g.nodes.get(run.current_node_id or "")
        if node is None or node.get("type") not in G.WAITING_TYPES:
            run.status = FlowRunStatus.FAILED
            return run
        prompt = run.context.get("_prompt") or {}
        choice = self._pick(prompt, event)

        if choice is not None and choice[0].startswith(MORE_PREFIX):
            await self._send_prompt(run, node, member, page=int(choice[0][len(MORE_PREFIX) :]))
            return run
        if choice is None:
            retries = int(run.context.get("_retries", 0)) + 1
            run.context = {**run.context, "_retries": retries}
            if retries > MAX_RETRIES:
                await self._handoff(
                    run,
                    member,
                    conv,
                    {"message": "Sizi bir ekip arkadaşımıza aktarıyoruz; en kısa sürede dönüş yapılacak."},
                )
                return run
            await self._send_text(run, member, "Lütfen aşağıdaki seçeneklerden birini seçin.")
            await self._send_prompt(run, node, member, page=int(prompt.get("page", 0)))
            return run

        cid, title = choice
        d = node.get("data") or {}
        ctx = {k: v for k, v in run.context.items() if k not in ("_retries", "_prompt")}
        if prompt.get("mode") == "province":
            # İl seçildi → aynı düğümde ilçe listesine geç
            ctx["_province_id"] = int(cid)
            if member.province_id is None:
                member.province_id = int(cid)
            run.context = ctx
            await self._send_prompt(run, node, member, page=0)
            return run
        if d.get("save_to"):
            ctx[d["save_to"]] = cid
            ctx[f"{d['save_to']}_title"] = title
        run.context = ctx
        run.status = FlowRunStatus.RUNNING
        run.expires_at = self.now + timedelta(hours=self.s.flow_run_ttl_hours)
        await self._advance(run, g, member, conv, g.next_after_reply(node["id"], cid), {"id": cid, "text": title})
        return run

    @staticmethod
    def _pick(prompt: dict[str, Any], event: InboundEvent) -> tuple[str, str] | None:
        options: list[list[str]] = prompt.get("options") or []
        if event.reply_id:
            for oid, title in options:
                if oid == event.reply_id:
                    return oid, title
            if event.reply_id.startswith(MORE_PREFIX):
                return event.reply_id, ""
        text = normalize(event.text)
        if not text:
            return None
        exact = [o for o in options if normalize(o[1]) == text or normalize(o[0]) == text]
        if len(exact) == 1:
            return exact[0][0], exact[0][1]
        partial = [o for o in options if text in normalize(o[1])]
        if len(partial) == 1:
            return partial[0][0], partial[0][1]
        return None

    # ------------------------------------------------------------ yürütme
    async def _advance(
        self,
        run: FlowRun,
        g: G.Graph,
        member: Member,
        conv: Conversation,
        node_id: str | None,
        reply: dict[str, Any],
    ) -> None:
        steps = 0
        while node_id:
            steps += 1
            if steps > self.s.flow_max_steps:
                run.status = FlowRunStatus.FAILED
                run.context = {**run.context, "_error": "Adım sınırı aşıldı"}
                return
            node = g.nodes.get(node_id)
            if node is None:
                break
            run.current_node_id = node_id
            ntype, d = node.get("type"), node.get("data") or {}
            try:
                if ntype == G.TRIGGER:
                    node_id = g.next_id(node_id)
                elif ntype == G.SEND_TEXT:
                    await self._send_text(run, member, self.render(d.get("text", ""), member, run.context))
                    node_id = g.next_id(node_id)
                elif ntype in G.WAITING_TYPES:
                    run.context = {k: v for k, v in run.context.items() if k != "_province_id"}
                    await self._send_prompt(run, node, member, page=0)
                    return
                elif ntype == G.CONDITION:
                    node_id = g.next_id(node_id, self._evaluate(d, member, run.context, reply))
                elif ntype == G.UPDATE_MEMBER:
                    await self._update_member(run, member, d)
                    node_id = g.next_id(node_id)
                elif ntype == G.ADD_TAG:
                    await self._tags(run, member, d)
                    node_id = g.next_id(node_id)
                elif ntype == G.NOTIFY_ADMIN:
                    await self._notify(run, member, conv, d)
                    node_id = g.next_id(node_id)
                elif ntype == G.HANDOFF:
                    await self._handoff(run, member, conv, d)
                    return
                else:  # END
                    break
            except WhatsAppError as e:
                run.status = FlowRunStatus.FAILED
                run.context = {**run.context, "_error": str(e)}
                log.warning("Akış mesajı gönderilemedi: %s", e)
                return
        run.status = FlowRunStatus.COMPLETED
        run.current_node_id = None
        run.context = {k: v for k, v in run.context.items() if k not in ("_prompt", "_retries")}

    # ------------------------------------------------------------ değişkenler / koşullar
    def render(self, text: str, member: Member, ctx: dict[str, Any], *, titles: bool = True) -> str:
        """Metin değişkenleri. Mesajlarda seçeneğin başlığı ("Saha / Stant"), alan güncellemede kimliği kullanılır."""

        def value(key: str) -> str:
            if key in ("uye_adi", "member.first_name"):
                return (member.full_name or "").split(" ")[0]
            if key == "member.full_name":
                return member.full_name or ""
            if key == "now":
                return self.now.isoformat()
            if key.startswith("context."):
                k = key[len("context.") :]
                if titles and ctx.get(f"{k}_title"):
                    return str(ctx[f"{k}_title"])
                return str(ctx.get(k) or "")
            return ""

        return _VAR.sub(lambda m: value(m.group(1)), text or "")

    @staticmethod
    def _subject(subject: str, member: Member, ctx: dict[str, Any], reply: dict[str, Any]) -> Any:
        if subject.startswith("reply."):
            return reply.get(subject[len("reply.") :])
        if subject.startswith("context."):
            return ctx.get(subject[len("context.") :])
        if subject.startswith("member."):
            v = getattr(member, subject[len("member.") :], None)
            return v.value if hasattr(v, "value") else v
        return None

    def _evaluate(self, d: dict[str, Any], member: Member, ctx: dict[str, Any], reply: dict[str, Any]) -> str:
        value = self._subject(d.get("subject", ""), member, ctx, reply)
        for b in d.get("branches") or []:
            op, target = b.get("operator", "equals"), b.get("value")
            if _compare(op, value, target):
                return b["handle"]
        return G.DEFAULT_HANDLE

    # ------------------------------------------------------------ eylemler
    async def _send_text(self, run: FlowRun, member: Member, text: str) -> None:
        await messaging.send_text(self.db, self.client, member, text, flow_run_id=run.id)

    async def _options(self, node: dict[str, Any], member: Member, ctx: dict[str, Any]) -> tuple[str, list]:
        """→ (mod, [(id, başlık, açıklama)])"""
        d = node.get("data") or {}
        if node.get("type") == G.SEND_BUTTONS:
            return "buttons", [(b["id"], b["title"], None) for b in d.get("buttons") or []]
        source = d.get("dynamic_rows")
        if source == "provinces" or (
            source == "districts_of_member_province" and not (ctx.get("_province_id") or member.province_id)
        ):
            rows = (await self.db.execute(select(Province.id, Province.name))).all()
            return "province", sorted(((str(i), n, None) for i, n in rows), key=lambda r: tr_sort_key(r[1]))
        if source == "districts_of_member_province":
            pid = ctx.get("_province_id") or member.province_id
            rows = (await self.db.execute(select(District.id, District.name).where(District.province_id == pid))).all()
            return "rows", sorted(((str(i), n, None) for i, n in rows), key=lambda r: tr_sort_key(r[1]))
        return "rows", [
            (r["id"], r["title"], r.get("description")) for s in d.get("sections") or [] for r in s.get("rows") or []
        ]

    async def _send_prompt(self, run: FlowRun, node: dict[str, Any], member: Member, page: int) -> None:
        d = node.get("data") or {}
        mode, options = await self._options(node, member, run.context)
        body = self.render(d.get("body", ""), member, run.context)
        phone = member.phone or ""
        if mode == "buttons":
            payload = payloads.build_reply_buttons(
                phone,
                body,
                [{"id": o[0], "title": o[1]} for o in options],
                header_text=d.get("header"),
                footer=d.get("footer"),
            )
        else:
            if mode == "province":
                body = "Önce ilinizi seçin. (Listede yoksa il adını yazabilirsiniz.)"
            paged = len(options) > payloads.MAX_LIST_ROWS
            chunk = options[page * PAGE_SIZE : (page + 1) * PAGE_SIZE] if paged else options
            rows = [{"id": o[0], "title": o[1][:24], **({"description": o[2]} if o[2] else {})} for o in chunk]
            if paged and (page + 1) * PAGE_SIZE < len(options):
                rows.append({"id": f"{MORE_PREFIX}{page + 1}", "title": "Diğer seçenekler ▸"})
            elif paged and page > 0:
                rows.append({"id": f"{MORE_PREFIX}0", "title": "◂ Başa dön"})
            if paged:
                body = f"{body}\n\n(Seçeneğinizi listede bulamazsanız adını yazabilirsiniz.)"
            payload = payloads.build_list(
                phone,
                body,
                "İl Seç" if mode == "province" else d.get("button", "Seç"),
                [{"title": (d.get("section_title") or "Seçenekler")[:24], "rows": rows}],
            )
        await messaging.send_interactive(self.db, self.client, member, payload, flow_run_id=run.id)
        run.status = FlowRunStatus.WAITING_INPUT
        run.current_node_id = node["id"]
        run.context = {
            **run.context,
            "_prompt": {
                "mode": mode,
                "page": page,
                "options": [[o[0], o[1]] for o in options],
            },
        }

    async def _update_member(self, run: FlowRun, member: Member, d: dict[str, Any]) -> None:
        for key, raw in (d.get("updates") or {}).items():
            value = self.render(raw, member, run.context, titles=False) if isinstance(raw, str) else raw
            if key == "opt_out_timestamp":
                continue  # set_consent tarafından yazılır
            if key == "opt_in_status":
                evidence = {
                    "flow": run.context.get("flow_key"),
                    "flow_run_id": str(run.id),
                    "message_id": run.context.get("trigger", {}).get("message_id"),
                }
                set_consent(self.db, member, bool(value), source="whatsapp", evidence=evidence)
            elif key == "membership_status":
                try:
                    status = MembershipStatus(value)
                except ValueError:
                    continue
                # Kayıtlı aktif üyeyi akış "aday" yapamaz; yalnızca aday kaydı güncellenir
                if not (status == MembershipStatus.PROSPECT and member.membership_status == MembershipStatus.ACTIVE):
                    member.membership_status = status
            elif key == "district_id":
                if not str(value).isdigit():
                    continue
                district = await self.db.get(District, int(value))
                if district is not None:
                    member.district_id, member.province_id = district.id, district.province_id
            elif key == "province_id":
                if str(value).isdigit() and await self.db.get(Province, int(value)) is not None:
                    member.province_id = int(value)
            elif key in ("role_title", "language"):
                setattr(member, key, str(value)[:100] or None)
        await self.db.flush()

    async def _tags(self, run: FlowRun, member: Member, d: dict[str, Any]) -> None:
        tags = [t for t in member.tags if t not in set(d.get("remove_tags") or [])]
        for t in d.get("tags") or []:
            if t not in tags:
                tags.append(t)
        member.tags = tags
        src = d.get("add_interest_from")
        if src and src.startswith("context."):
            interest = run.context.get(src[len("context.") :])
            if interest and interest not in member.interests:
                member.interests = [*member.interests, str(interest)]
        if d.get("attendance") and run.context.get("event_id"):
            stmt = insert(EventAttendance).values(
                event_id=uuid.UUID(run.context["event_id"]),
                member_id=member.id,
                status=AttendanceStatus(d["attendance"]),
                source="whatsapp",
                responded_at=self.now,
            )
            await self.db.execute(
                stmt.on_conflict_do_update(
                    index_elements=[EventAttendance.event_id, EventAttendance.member_id],
                    set_={
                        "status": stmt.excluded.status,
                        "responded_at": stmt.excluded.responded_at,
                        "source": stmt.excluded.source,
                    },
                )
            )
        await self.db.flush()

    async def _admins(self, member: Member, target: str) -> list[User]:
        """Hedef rol → üyenin bölgesindeki aktif yöneticiler; yoksa bir üst kademe."""
        return await region_admins(self.db, member.province_id, member.district_id, target)

    async def _notify(self, run: FlowRun, member: Member, conv: Conversation, d: dict[str, Any]) -> None:
        admins = await self._admins(member, d.get("target", "district_admin"))
        title = self.render(d.get("title", "Akış bildirimi"), member, run.context)
        body = self.render(d.get("body", ""), member, run.context)
        assignee = admins[0] if admins else None
        for u in admins:
            self.db.add(
                Notification(user_id=u.id, type="flow", title=title, body=body, link=f"/gelen-kutusu?k={conv.id}")
            )
        self.db.add(
            Task(
                title=title,
                description=body,
                member_id=member.id,
                conversation_id=conv.id,
                province_id=member.province_id,
                district_id=member.district_id,
                assigned_user_id=assignee.id if assignee else None,
            )
        )
        if d.get("create_volunteer_application"):
            interest_key = run.context.get("ilgi_alani")
            self.db.add(
                VolunteerApplication(
                    member_id=member.id,
                    province_id=member.province_id,
                    district_id=member.district_id,
                    interest=run.context.get("ilgi_alani_title") or interest_key,
                    requested_task=run.context.get("gorev_title") or run.context.get("gorev"),
                    status=VolunteerApplicationStatus.ASSIGNED if assignee else VolunteerApplicationStatus.NEW,
                    assigned_user_id=assignee.id if assignee else None,
                )
            )
        await self.db.flush()

    async def _handoff(self, run: FlowRun, member: Member, conv: Conversation, d: dict[str, Any]) -> None:
        if d.get("message"):
            await self._send_text(run, member, self.render(d["message"], member, run.context))
        admins = await self._admins(member, d.get("assign_to") or d.get("target") or "district_admin")
        conv.bot_active = False
        if admins and conv.assigned_user_id is None:
            conv.assigned_user_id = admins[0].id
            conv.status = ConversationStatus.ASSIGNED
        notify = [u for u in admins if conv.assigned_user_id in (None, u.id)][:1] or admins[:1]
        for u in notify:
            self.db.add(
                Notification(
                    user_id=u.id,
                    type="handoff",
                    title="Canlı destek talebi",
                    body=f"{member.full_name} canlı temsilci bekliyor.",
                    link=f"/gelen-kutusu?k={conv.id}",
                )
            )
        run.status = FlowRunStatus.HANDED_OFF
        run.context = {k: v for k, v in run.context.items() if k not in ("_prompt", "_retries")}
        await self.db.flush()


def _compare(op: str, value: Any, target: Any) -> bool:
    if op == "exists":
        return value not in (None, "", [])
    if op == "not_exists":
        return value in (None, "", [])
    if value is None:
        return False
    if op == "in":
        return normalize(str(value)) in {normalize(str(t)) for t in (target or [])}
    if op == "contains":
        if isinstance(value, list):
            return target in value
        return normalize(str(target)) in normalize(str(value))
    equal = normalize(str(value)) == normalize(str(target))
    return equal if op == "equals" else not equal
