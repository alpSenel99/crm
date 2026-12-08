"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, BotOff, CheckCheck, Clock, FileText, RotateCcw, SendHorizontal, UserRound } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { TemplateSendDialog } from "@/components/inbox/template-send";
import { Badge, ConsentMark } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Select, Textarea } from "@/components/ui/field";
import { Empty, ErrorNote, Spinner } from "@/components/ui/page";
import { Thread } from "@/components/wa/bubble";
import { api, type Schemas, unwrap } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useDebounced } from "@/lib/hooks";
import { CONV_STATUS, RUN_STATUS } from "@/lib/labels";
import { cn, fmtAgo, fmtDateTime, fmtPhone } from "@/lib/utils";

type Conv = Schemas["ConversationOut"];
type Tab = "mine" | "unassigned" | "open" | "resolved";

const TABS: { key: Tab; label: string }[] = [
  { key: "mine", label: "Bana atanan" },
  { key: "unassigned", label: "Atanmamış" },
  { key: "open", label: "Tüm açıklar" },
  { key: "resolved", label: "Çözülen" },
];

function windowLabel(sec: number) {
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  return h ? `${h} sa ${m} dk` : `${m} dk`;
}

export function InboxPage() {
  const { can } = useAuth();
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const selected = params.get("k");
  const memberParam = params.get("uye");
  const [tab, setTab] = useState<Tab>(can("inbox:assign") ? "unassigned" : "mine");
  const [q, setQ] = useState("");
  const dq = useDebounced(q, 300);

  const select = (id: string | null) => {
    const sp = new URLSearchParams(params);
    sp.delete("uye");
    if (id) sp.set("k", id);
    else sp.delete("k");
    router.replace(`${pathname}?${sp}`, { scroll: false });
  };

  // Üye kartından gelindiyse üyenin en son konuşmasını aç
  const byMember = useQuery({
    queryKey: ["conversations", "member", memberParam],
    queryFn: () =>
      unwrap(api.GET("/api/v1/inbox/conversations", { params: { query: { member_id: memberParam!, limit: 1 } } })),
    enabled: !!memberParam,
  });
  useEffect(() => {
    const first = byMember.data?.items[0];
    if (first) select(first.id);
  }, [byMember.data]); // eslint-disable-line react-hooks/exhaustive-deps

  const list = useQuery({
    queryKey: ["conversations", tab, dq],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/inbox/conversations", {
          params: {
            query: {
              ...(tab === "mine" ? { assigned: "me" } : tab === "unassigned" ? { assigned: "unassigned" } : {}),
              ...(tab === "resolved" ? { status: ["RESOLVED"] } : {}),
              ...(dq ? { q: dq } : {}),
              limit: 100,
            },
          },
        }),
      ),
    placeholderData: keepPreviousData,
    refetchInterval: 10_000,
  });

  return (
    <div className="flex h-[calc(100dvh-52px)] lg:h-dvh">
      <section
        className={cn(
          "flex w-full shrink-0 flex-col border-r border-rule bg-surface md:w-[340px]",
          selected && "hidden md:flex",
        )}
        aria-label="Konuşmalar"
      >
        <div className="border-b border-rule-2 px-4 pt-5 pb-3">
          <h1 className="font-cond text-[22px] font-semibold">Gelen kutusu</h1>
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ad veya telefonla ara" className="mt-3" aria-label="Konuşma ara" />
          <div className="mt-3 flex flex-wrap gap-1" role="tablist">
            {TABS.filter((t) => t.key !== "unassigned" || can("inbox:assign")).map((t) => (
              <button
                key={t.key}
                type="button"
                role="tab"
                aria-selected={tab === t.key}
                onClick={() => setTab(t.key)}
                className={cn(
                  "rounded-[6px] px-2 py-1 text-[13px]",
                  tab === t.key ? "bg-ink text-white" : "text-ink-2 hover:bg-rule-2 hover:text-ink",
                )}
              >
                {t.label}
              </button>
            ))}
          </div>
        </div>
        <div className="flex-1 overflow-y-auto">
          {list.isPending ? (
            <Spinner className="p-4" />
          ) : list.error ? (
            <ErrorNote error={list.error} className="m-3" />
          ) : list.data.items.length === 0 ? (
            <p className="px-4 py-10 text-center text-sm text-ink-3">
              {tab === "mine" ? "Size atanmış açık konuşma yok." : "Bu görünümde konuşma yok."}
            </p>
          ) : (
            <ul>
              {list.data.items.map((c) => (
                <ConvItem key={c.id} c={c} active={c.id === selected} onClick={() => select(c.id)} />
              ))}
            </ul>
          )}
        </div>
      </section>
      <section className={cn("min-w-0 flex-1", !selected && "hidden md:block")}>
        {selected ? (
          <ConversationPane key={selected} id={selected} onBack={() => select(null)} />
        ) : (
          <div className="grid h-full place-items-center bg-wa-chat/60 p-6">
            <Empty title="Bir konuşma seçin" className="max-w-sm bg-surface/80">
              Üyeler WhatsApp&apos;tan yazdıkça konuşmalar soldaki listeye düşer. Bot devredeyken yanıtları karar ağacı verir.
            </Empty>
          </div>
        )}
      </section>
    </div>
  );
}

function ConvItem({ c, active, onClick }: { c: Conv; active: boolean; onClick: () => void }) {
  const unanswered = c.last_message?.direction === "INBOUND";
  return (
    <li>
      <button
        type="button"
        onClick={onClick}
        aria-current={active ? "true" : undefined}
        className={cn(
          "flex w-full gap-3 border-b border-rule-2 px-4 py-3 text-left hover:bg-paper",
          active && "bg-compass-wash hover:bg-compass-wash",
        )}
      >
        <span className="grid size-9 shrink-0 place-items-center rounded-full bg-rule-2 text-[13px] font-semibold text-ink-2">
          {c.member.full_name.slice(0, 1)}
        </span>
        <span className="min-w-0 flex-1">
          <span className="flex items-baseline justify-between gap-2">
            <span className={cn("truncate text-[14px]", unanswered ? "font-semibold" : "font-medium")}>{c.member.full_name}</span>
            <span className={cn("shrink-0 text-[12px]", unanswered ? "text-compass" : "text-ink-3")}>
              {fmtAgo(c.last_message_at)}
            </span>
          </span>
          <span className="mt-0.5 flex items-center gap-1 text-[13px] text-ink-2">
            {c.last_message?.direction === "OUTBOUND" ? <CheckCheck className="size-3.5 shrink-0 text-ink-3" aria-label="Giden" /> : null}
            <span className="truncate">{c.last_message?.preview ?? "Mesaj yok"}</span>
          </span>
          <span className="mt-1 flex flex-wrap items-center gap-1.5 text-[12px] text-ink-3">
            {c.bot_active ? (
              <span className="inline-flex items-center gap-0.5">
                <Bot className="size-3.5" /> Bot
              </span>
            ) : null}
            {c.assigned_user_name ? (
              <span className="inline-flex items-center gap-0.5">
                <UserRound className="size-3.5" /> {c.assigned_user_name}
              </span>
            ) : null}
            {c.member.district_name ? <span>{c.member.district_name}</span> : null}
          </span>
        </span>
      </button>
    </li>
  );
}

function ConversationPane({ id, onBack }: { id: string; onBack: () => void }) {
  const { me, can } = useAuth();
  const qc = useQueryClient();
  const [text, setText] = useState("");
  const [older, setOlder] = useState<Schemas["MessageOut"][]>([]);
  const [noMore, setNoMore] = useState(false);
  const [templateOpen, setTemplateOpen] = useState(false);
  const scroller = useRef<HTMLDivElement>(null);
  const path = { params: { path: { conv_id: id } } };

  const q = useQuery({
    queryKey: ["conversation", id],
    queryFn: () => unwrap(api.GET("/api/v1/inbox/conversations/{conv_id}", { params: { path: { conv_id: id }, query: { limit: 50 } } })),
    refetchInterval: 5000,
  });
  const lastId = q.data?.messages.at(-1)?.id;
  useEffect(() => {
    scroller.current?.scrollTo({ top: scroller.current.scrollHeight });
  }, [lastId]);

  const refresh = (c?: Conv) => {
    qc.invalidateQueries({ queryKey: ["conversation", id] });
    qc.invalidateQueries({ queryKey: ["conversations"] });
    qc.invalidateQueries({ queryKey: ["inbox-summary"] });
    if (c) qc.setQueryData(["conversation", id], (old: Schemas["ConversationDetail"] | undefined) => (old ? { ...old, ...c } : old));
  };
  const reply = useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/inbox/conversations/{conv_id}/reply", { ...path, body: { text } })),
    onSuccess: () => {
      setText("");
      refresh();
    },
    onError: (e) => toast.error(e.message),
  });
  const action = useMutation({
    mutationFn: async (a: { kind: "assign"; user_id: string | null } | { kind: "resolve" | "reopen" } | { kind: "bot"; active: boolean }) => {
      if (a.kind === "assign")
        return unwrap(api.POST("/api/v1/inbox/conversations/{conv_id}/assign", { ...path, body: { user_id: a.user_id } }));
      if (a.kind === "bot") return unwrap(api.POST("/api/v1/inbox/conversations/{conv_id}/bot", { ...path, body: { active: a.active } }));
      if (a.kind === "resolve") return unwrap(api.POST("/api/v1/inbox/conversations/{conv_id}/resolve", path));
      return unwrap(api.POST("/api/v1/inbox/conversations/{conv_id}/reopen", path));
    },
    onSuccess: (c) => refresh(c),
    onError: (e) => toast.error(e.message),
  });

  async function loadOlder() {
    const first = older[0] ?? q.data?.messages[0];
    if (!first) return;
    const res = await unwrap(
      api.GET("/api/v1/inbox/conversations/{conv_id}", { params: { path: { conv_id: id }, query: { before: first.created_at, limit: 50 } } }),
    );
    if (res.messages.length < 50) setNoMore(true);
    setOlder([...res.messages, ...older]);
  }

  if (q.isPending) return <Spinner className="p-6" />;
  if (q.error) return <ErrorNote error={q.error} className="m-6" />;
  const c = q.data;
  const messages = [...older, ...c.messages];
  const resolved = c.status === "RESOLVED";
  const st = CONV_STATUS[c.status];
  const canReply = can("inbox:reply") && !resolved;

  return (
    <div className="flex h-full">
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center gap-3 border-b border-rule bg-surface px-4 py-2.5">
          <Button size="sm" variant="ghost" className="md:hidden" onClick={onBack}>
            Geri
          </Button>
          <div className="min-w-0 flex-1">
            <p className="truncate font-medium">{c.member.full_name}</p>
            <p className="truncate text-[12.5px] text-ink-3">
              {fmtPhone(c.member.phone)}
              {c.member.district_name ? `, ${c.member.district_name}` : ""}
            </p>
          </div>
          <Badge tone={st?.tone}>{st?.label}</Badge>
          {resolved ? (
            can("inbox:assign") ? (
              <Button size="sm" onClick={() => action.mutate({ kind: "reopen" })}>
                <RotateCcw /> Yeniden aç
              </Button>
            ) : null
          ) : can("inbox:reply") ? (
            <Button size="sm" onClick={() => action.mutate({ kind: "resolve" })}>
              <CheckCheck /> Çözüldü
            </Button>
          ) : null}
        </header>
        <div ref={scroller} className="flex-1 overflow-y-auto bg-wa-chat px-4 py-3 lg:px-10">
          {messages.length >= 50 && !noMore ? (
            <div className="mb-2 text-center">
              <Button size="sm" variant="ghost" onClick={loadOlder}>
                Daha eski mesajlar
              </Button>
            </div>
          ) : null}
          {messages.length ? <Thread messages={messages} /> : <p className="mt-10 text-center text-sm text-ink-3">Henüz mesaj yok.</p>}
        </div>
        {canReply ? (
          c.service_window_open ? (
            <form
              className="flex items-end gap-2 border-t border-rule bg-[#f0f2f5] px-3 py-2.5"
              onSubmit={(e) => {
                e.preventDefault();
                if (text.trim()) reply.mutate();
              }}
            >
              <div className="min-w-0 flex-1">
                <p className="mb-1 flex items-center gap-1 text-[12px] text-ink-3">
                  <Clock className="size-3.5" /> Serbest yanıt için {windowLabel(c.service_window_remaining_sec)} kaldı
                  {c.bot_active ? ". Yanıt yazarsanız bot bu konuşmada durur." : "."}
                </p>
                <Textarea
                  value={text}
                  onChange={(e) => setText(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      if (text.trim()) reply.mutate();
                    }
                  }}
                  placeholder="Mesaj yazın. Enter gönderir, Shift+Enter yeni satır."
                  className="max-h-40 min-h-10 resize-none"
                  rows={1}
                  aria-label="Yanıt"
                />
              </div>
              <Button type="submit" variant="primary" size="icon" className="size-10" disabled={!text.trim() || reply.isPending} aria-label="Gönder">
                <SendHorizontal />
              </Button>
            </form>
          ) : (
            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-rule bg-warn-wash px-4 py-3 text-sm text-warn">
              <span>Üye son 24 saatte yazmadı. Meta kuralı gereği yalnızca onaylı şablonla yazabilirsiniz.</span>
              {can("campaign:send") && c.member.opt_in_status ? (
                <Button size="sm" onClick={() => setTemplateOpen(true)}>
                  <FileText /> Şablonla yaz
                </Button>
              ) : null}
            </div>
          )
        ) : null}
      </div>
      <InfoPanel conv={c} onAction={action.mutate} busy={action.isPending} meId={me?.id} />
      <TemplateSendDialog memberId={c.member.id} open={templateOpen} onOpenChange={setTemplateOpen} onSent={() => refresh()} />
    </div>
  );
}

function InfoPanel({
  conv,
  onAction,
  busy,
  meId,
}: {
  conv: Schemas["ConversationDetail"];
  onAction: (a: { kind: "assign"; user_id: string | null } | { kind: "bot"; active: boolean }) => void;
  busy: boolean;
  meId?: string;
}) {
  const { can } = useAuth();
  const qc = useQueryClient();
  const [note, setNote] = useState("");
  const users = useQuery({
    queryKey: ["users", "assignable"],
    queryFn: () => unwrap(api.GET("/api/v1/users", { params: { query: { limit: 200 } } })),
    enabled: can("user:read") && can("inbox:assign"),
    staleTime: 60_000,
  });
  const addNote = useMutation({
    mutationFn: () =>
      unwrap(api.POST("/api/v1/inbox/conversations/{conv_id}/notes", { params: { path: { conv_id: conv.id } }, body: { body: note } })),
    onSuccess: () => {
      setNote("");
      qc.invalidateQueries({ queryKey: ["conversation", conv.id] });
    },
    onError: (e) => toast.error(e.message),
  });
  const userName = (id: string | null) =>
    id === meId ? "Siz" : (users.data?.items.find((u) => u.id === id)?.full_name ?? "Bir kullanıcı");
  const resolved = conv.status === "RESOLVED";
  const run = conv.active_run;

  return (
    <aside className="hidden w-[300px] shrink-0 overflow-y-auto border-l border-rule bg-surface xl:block" aria-label="Üye ve konuşma bilgisi">
      <div className="border-b border-rule-2 p-4">
        <Link href={`/uyeler/${conv.member.id}`} className="font-medium hover:text-compass">
          {conv.member.full_name}
        </Link>
        <p className="mt-0.5 text-[13px] text-ink-2">
          {[conv.member.district_name, conv.member.province_name].filter(Boolean).join(", ") || "Bölge yok"}
        </p>
        <div className="mt-2">
          <ConsentMark optIn={conv.member.opt_in_status} />
        </div>
        {conv.member.tags.length ? (
          <div className="mt-2 flex flex-wrap gap-1">
            {conv.member.tags.map((t) => (
              <span key={t} className="rounded-[4px] bg-rule-2 px-1.5 text-[12px] leading-5 text-ink-2">
                {t}
              </span>
            ))}
          </div>
        ) : null}
      </div>

      <div className="space-y-3 border-b border-rule-2 p-4 text-sm">
        <p className="text-[12.5px] text-ink-3">Sorumlu</p>
        {can("inbox:assign") && !resolved ? (
          users.data ? (
            <Select
              value={conv.assigned_user_id ?? ""}
              disabled={busy}
              onChange={(e) => onAction({ kind: "assign", user_id: e.target.value || null })}
              aria-label="Sorumlu kişi"
            >
              <option value="">Atanmamış</option>
              {users.data.items
                .filter((u) => u.is_active)
                .map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.id === meId ? `${u.full_name} (siz)` : u.full_name}
                  </option>
                ))}
            </Select>
          ) : (
            <Button size="sm" disabled={busy || conv.assigned_user_id === meId} onClick={() => onAction({ kind: "assign", user_id: meId ?? null })}>
              Konuşmayı üstlen
            </Button>
          )
        ) : (
          <p>{conv.assigned_user_name ?? "Atanmamış"}</p>
        )}
      </div>

      <div className="space-y-2 border-b border-rule-2 p-4 text-sm">
        <div className="flex items-center justify-between">
          <p className="flex items-center gap-1.5">
            {conv.bot_active ? <Bot className="size-4 text-compass" /> : <BotOff className="size-4 text-ink-3" />}
            {conv.bot_active ? "Bot yanıtlıyor" : "Bot durduruldu"}
          </p>
          {can("inbox:assign") && !resolved ? (
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => onAction({ kind: "bot", active: !conv.bot_active })}>
              {conv.bot_active ? "Durdur" : "Başlat"}
            </Button>
          ) : null}
        </div>
        {run ? (
          <div className="rounded-[6px] bg-paper px-3 py-2 text-[13px]">
            <p className="font-medium">{run.flow_name}</p>
            <p className="mt-0.5 text-ink-2">{RUN_STATUS[run.status]?.label ?? run.status}</p>
          </div>
        ) : null}
      </div>

      <div className="p-4">
        <p className="mb-2 text-[12.5px] text-ink-3">İç notlar, yalnızca ekip görür</p>
        <ul className="space-y-2">
          {conv.notes.map((n) => (
            <li key={n.id} className="rounded-[6px] border-l-2 border-warn bg-warn-wash/60 px-3 py-2 text-[13px]">
              <p className="whitespace-pre-wrap">{n.body}</p>
              <p className="mt-1 text-[12px] text-ink-3">
                {userName(n.author_user_id)}, {fmtDateTime(n.created_at)}
              </p>
            </li>
          ))}
        </ul>
        {can("inbox:reply") ? (
          <form
            className="mt-3 space-y-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (note.trim()) addNote.mutate();
            }}
          >
            <Textarea value={note} onChange={(e) => setNote(e.target.value)} placeholder="Not ekleyin" className="min-h-16 text-[13px]" aria-label="İç not" />
            <Button size="sm" type="submit" disabled={!note.trim() || addNote.isPending}>
              Notu kaydet
            </Button>
          </form>
        ) : null}
      </div>
    </aside>
  );
}
