"use client";

import { useEffect, useState } from "react";
import { Check, CheckCheck, CircleAlert, Clock, ImageIcon, List, Reply, Video } from "lucide-react";
import { fetchBlobUrl, type Schemas } from "@/lib/api";
import { MSG_STATUS } from "@/lib/labels";
import { cn, fmtTime } from "@/lib/utils";

type Msg = Schemas["MessageOut"];
type Interactive = {
  type?: string;
  header?: { text?: string; type?: string };
  body?: { text?: string };
  footer?: { text?: string };
  action?: {
    button?: string;
    buttons?: { reply?: { id: string; title: string } }[];
    sections?: { title?: string; rows?: { id: string; title: string; description?: string }[] }[];
  };
};
type TemplatePreview = {
  name?: string;
  header?: string;
  body?: string;
  footer?: string;
  buttons?: string[];
  cards?: { body?: string; header?: string; buttons?: string[] }[];
};

/** WhatsApp metin biçimlendirmesi: *kalın*, _italik_, ~üstü çizili~ */
export function WaText({ text }: { text: string }) {
  const parts = text.split(/(\*[^*\n]+\*|_[^_\n]+_|~[^~\n]+~)/g);
  return (
    <span className="whitespace-pre-wrap break-words">
      {parts.map((p, i) => {
        if (/^\*[^*]+\*$/.test(p)) return <strong key={i}>{p.slice(1, -1)}</strong>;
        if (/^_[^_]+_$/.test(p)) return <em key={i}>{p.slice(1, -1)}</em>;
        if (/^~[^~]+~$/.test(p)) return <s key={i}>{p.slice(1, -1)}</s>;
        return p;
      })}
    </span>
  );
}

function StatusTick({ status }: { status: string }) {
  const label = MSG_STATUS[status] ?? status;
  const icon =
    status === "READ" ? (
      <CheckCheck className="size-3.5 text-[#53bdeb]" />
    ) : status === "DELIVERED" ? (
      <CheckCheck className="size-3.5" />
    ) : status === "SENT" ? (
      <Check className="size-3.5" />
    ) : status === "FAILED" ? (
      <CircleAlert className="size-3.5 text-error" />
    ) : (
      <Clock className="size-3" />
    );
  return (
    <span title={label} aria-label={label} className="inline-flex">
      {icon}
    </span>
  );
}

export function TemplateCard({ p }: { p: TemplatePreview }) {
  return (
    <div className="space-y-1">
      {p.header ? (
        ["IMAGE", "VIDEO"].includes(p.header) ? (
          <div className="mb-1 grid h-28 place-items-center rounded-[6px] bg-black/8 text-ink-3">
            {p.header === "VIDEO" ? <Video className="size-6" /> : <ImageIcon className="size-6" />}
          </div>
        ) : (
          <p className="font-semibold">{p.header}</p>
        )
      ) : null}
      {p.body ? <WaText text={p.body} /> : null}
      {p.footer ? <p className="text-[12px] text-ink-3">{p.footer}</p> : null}
      {p.cards?.length ? (
        <div className="-mx-1 mt-1 flex gap-1.5 overflow-x-auto pb-1">
          {p.cards.map((c, i) => (
            <div key={i} className="w-44 shrink-0 rounded-[8px] bg-white p-1.5 text-[13px] shadow-sm">
              <div className="mb-1 grid h-20 place-items-center rounded-[6px] bg-black/8 text-ink-3">
                {c.header === "VIDEO" ? <Video className="size-5" /> : <ImageIcon className="size-5" />}
              </div>
              {c.body ? <WaText text={c.body} /> : null}
              {c.buttons?.map((b) => (
                <p key={b} className="mt-1 border-t border-black/8 pt-1 text-center text-[#027eb5]">
                  {b}
                </p>
              ))}
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}

function Buttons({ labels, icon }: { labels: string[]; icon?: React.ReactNode }) {
  return (
    <div className="mt-1 -mx-2 -mb-1 border-t border-black/8">
      {labels.map((b) => (
        <p key={b} className="flex items-center justify-center gap-1 border-b border-black/8 py-1.5 text-[13.5px] text-[#027eb5] last:border-b-0">
          {icon}
          {b}
        </p>
      ))}
    </div>
  );
}

function Body({ m, hideButtons }: { m: Msg; hideButtons?: boolean }) {
  const c = m.content as Record<string, unknown>;
  if (c.redacted) return <span className="text-ink-3 italic">KVKK kapsamında silindi</span>;
  switch (m.type) {
    case "text":
      return <WaText text={String(c.text ?? "")} />;
    case "template": {
      const p = (c.preview ?? {}) as TemplatePreview;
      return (
        <>
          <TemplateCard p={p} />
          {p.buttons?.length && !hideButtons ? <Buttons labels={p.buttons} icon={<Reply className="size-3.5" />} /> : null}
        </>
      );
    }
    case "interactive_buttons":
    case "interactive_list": {
      const it = (c.interactive ?? {}) as Interactive;
      const isList = m.type === "interactive_list";
      return (
        <>
          {it.header?.text ? <p className="font-semibold">{it.header.text}</p> : null}
          <WaText text={it.body?.text ?? ""} />
          {it.footer?.text ? <p className="text-[12px] text-ink-3">{it.footer.text}</p> : null}
          {hideButtons ? null : isList ? (
            <Buttons labels={[it.action?.button ?? "Seçenekler"]} icon={<List className="size-3.5" />} />
          ) : (
            <Buttons labels={(it.action?.buttons ?? []).map((b) => b.reply?.title ?? "")} />
          )}
        </>
      );
    }
    case "button_reply":
    case "list_reply":
      return (
        <span>
          <WaText text={String(c.title ?? c.text ?? "")} />
          {c.description ? <span className="block text-[12px] text-ink-3">{String(c.description)}</span> : null}
        </span>
      );
    case "image":
    case "video":
      return (
        <span className="flex flex-col gap-1">
          <InboundMedia kind={m.type} assetId={c.asset_id ? String(c.asset_id) : null} error={c.media_error ? String(c.media_error) : null} />
          {c.caption ? <WaText text={String(c.caption)} /> : null}
        </span>
      );
    default:
      return <span className="text-ink-3 italic">Desteklenmeyen mesaj türü</span>;
  }
}

/** Gelen fotoğraf/video önizlemesi: dosya yetkili istekle blob olarak alınır, ayrılırken nesne URL'si bırakılır. */
export function InboundMedia({ kind, assetId, error }: { kind: string; assetId: string | null; error: string | null }) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!assetId) return;
    let created: string | null = null;
    let cancelled = false;
    fetchBlobUrl(`/api/v1/media/${assetId}/file`)
      .then((u) => {
        if (cancelled) URL.revokeObjectURL(u);
        else {
          created = u;
          setUrl(u);
        }
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
      if (created) URL.revokeObjectURL(created);
    };
  }, [assetId]);

  const Icon = kind === "video" ? Video : ImageIcon;
  const label = kind === "video" ? "Video" : "Fotoğraf";
  if (error) {
    return (
      <span className="flex items-center gap-1.5 text-[13px] text-ink-3">
        <Icon className="size-4" />
        {error}
      </span>
    );
  }
  if (!assetId || failed) {
    return (
      <span className="flex items-center gap-1.5 text-[13px] text-ink-3">
        <Icon className="size-4" />
        {failed ? `${label} yüklenemedi` : "Dosya alınıyor…"}
      </span>
    );
  }
  if (!url) return <span className="block h-32 w-48 animate-pulse rounded-[6px] bg-black/5" aria-label={label} />;
  if (kind === "video") return <video src={url} controls className="max-h-64 max-w-full rounded-[6px]" />;
  return (
    <a href={url} target="_blank" rel="noreferrer">
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={url} alt={label} className="max-h-64 max-w-full rounded-[6px] object-cover" />
    </a>
  );
}

/** Gelen kutusu, üye geçmişi ve simülatörde ortak mesaj balonu. */
export function Bubble({
  m,
  perspective = "agent",
  hideButtons,
}: {
  m: Msg;
  perspective?: "agent" | "member";
  hideButtons?: boolean;
}) {
  const outbound = m.direction === "OUTBOUND";
  const mine = perspective === "agent" ? outbound : !outbound;
  const err = m.error as { title?: string; message?: string; code?: number } | null;
  return (
    <div className={cn("flex", mine ? "justify-end" : "justify-start")}>
      <div
        className={cn(
          "relative max-w-[78%] rounded-[8px] px-2 pt-1.5 pb-1 text-[14px] leading-snug text-[#111b21] shadow-[0_1px_0.5px_rgba(11,20,26,0.13)]",
          mine ? "rounded-tr-[2px] bg-wa-out" : "rounded-tl-[2px] bg-white",
        )}
      >
        <Body m={m} hideButtons={hideButtons} />
        <span className="float-right mt-1 ml-2 inline-flex translate-y-0.5 items-center gap-1 text-[11px] text-[#667781]">
          {m.campaign_id ? <span>kampanya</span> : null}
          {fmtTime(m.created_at)}
          {outbound ? <StatusTick status={m.status} /> : null}
        </span>
        {m.status === "FAILED" && err ? (
          <p className="clear-both mt-1 border-t border-error/20 pt-1 text-[12px] text-error">
            İletilemedi{err.code ? ` (${err.code})` : ""}: {err.message ?? err.title ?? "bilinmeyen hata"}
          </p>
        ) : null}
      </div>
    </div>
  );
}

const dayFmt = new Intl.DateTimeFormat("tr-TR", { day: "numeric", month: "long", year: "numeric", timeZone: "Europe/Istanbul" });

/** Mesajları gün ayraçlarıyla sıralı gösterir (eski → yeni). */
export function Thread({ messages, perspective }: { messages: Msg[]; perspective?: "agent" | "member" }) {
  const dayOf = (m: Msg) => dayFmt.format(new Date(m.created_at));
  return (
    <div className="space-y-1.5">
      {messages.map((m, i) => {
        const day = dayOf(m);
        const sep = i === 0 || dayOf(messages[i - 1]) !== day;
        return (
          <div key={m.id}>
            {sep ? (
              <div className="my-3 flex justify-center">
                <span className="rounded-[6px] bg-white/90 px-2.5 py-0.5 text-[12px] text-[#54656f] shadow-sm">{day}</span>
              </div>
            ) : null}
            <Bubble m={m} perspective={perspective} />
          </div>
        );
      })}
    </div>
  );
}
