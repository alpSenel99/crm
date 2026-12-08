"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { List, SendHorizontal, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { ConsentMark } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/field";
import { ErrorNote, PageHeader, Spinner } from "@/components/ui/page";
import { Bubble } from "@/components/wa/bubble";
import { PhoneFrame } from "@/components/wa/phone";
import { ApiError, api, type Schemas, unwrap } from "@/lib/api";
import { useDebounced } from "@/lib/hooks";
import { MSG_STATUS } from "@/lib/labels";
import { cn, fmtPhone, fmtTime } from "@/lib/utils";

type Msg = Schemas["MessageOut"];
type Inbound = Schemas["SimInboundRequest"];
type Row = { id: string; title: string; description?: string };

/** Mock modda üyenin telefonunu taklit eder: yazılanlar imzalı webhook olarak uygulamaya gider. */
export function SimulatorPage() {
  const [q, setQ] = useState("");
  const dq = useDebounced(q, 300);
  const [memberId, setMemberId] = useState<string | null>(null);
  const members = useQuery({
    queryKey: ["sim-members", dq],
    queryFn: () => unwrap(api.GET("/api/v1/members", { params: { query: { q: dq || null, limit: 30, sort: "-last_inbound" } } })),
    placeholderData: keepPreviousData,
  });
  return (
    <>
      <PageHeader
        title="WhatsApp simülatörü"
        description="Gerçek mesaj gönderilmez. Üyenin yerine yazdığınız mesajlar imzalı webhook olarak uygulamaya gelir; bot, gelen kutusu ve kampanya raporları gerçekteki gibi çalışır."
      />
      <div className="grid gap-6 lg:grid-cols-[280px_minmax(0,1fr)]">
        <aside className="self-start rounded-[10px] border border-rule bg-surface">
          <div className="border-b border-rule-2 p-3">
            <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Üye ara" aria-label="Üye ara" />
          </div>
          <ul className="max-h-[560px] overflow-y-auto">
            {members.data?.items
              .filter((m) => m.phone)
              .map((m) => (
                <li key={m.id}>
                  <button
                    type="button"
                    onClick={() => setMemberId(m.id)}
                    aria-current={memberId === m.id ? "true" : undefined}
                    className={cn(
                      "w-full border-b border-rule-2 px-3 py-2 text-left text-sm hover:bg-paper",
                      memberId === m.id && "bg-compass-wash hover:bg-compass-wash",
                    )}
                  >
                    <span className="block font-medium">{m.full_name}</span>
                    <span className="block text-[12.5px] text-ink-3">
                      {fmtPhone(m.phone)}
                      {m.district_name ? `, ${m.district_name}` : ""}
                    </span>
                  </button>
                </li>
              ))}
          </ul>
        </aside>
        {memberId ? <SimPhone key={memberId} memberId={memberId} /> : <p className="pt-10 text-sm text-ink-3">Soldan bir üye seçin.</p>}
      </div>
    </>
  );
}

function SimPhone({ memberId }: { memberId: string }) {
  const qc = useQueryClient();
  const [text, setText] = useState("");
  const [profileName, setProfileName] = useState("");
  const [listFor, setListFor] = useState<{ msg: Msg; rows: { title?: string; rows: Row[] }[]; button: string } | null>(null);
  const [selected, setSelected] = useState<Msg | null>(null);
  const [lastPayload, setLastPayload] = useState<unknown>(null);
  const scroller = useRef<HTMLDivElement>(null);

  const conv = useQuery({
    queryKey: ["sim-conv", memberId],
    queryFn: () => unwrap(api.GET("/api/v1/simulator/conversations/{member_id}", { params: { path: { member_id: memberId } } })),
    refetchInterval: 3000,
  });
  const count = conv.data?.messages.length;
  useEffect(() => {
    scroller.current?.scrollTo({ top: scroller.current.scrollHeight, behavior: "smooth" });
  }, [count]);

  const after = (r: Schemas["SimResult"]) => {
    setLastPayload(r.payloads.at(-1) ?? null);
    const bad = r.webhook_responses.find((w) => (w as { status_code: number }).status_code >= 300);
    if (bad) toast.error(`Webhook ${String((bad as { status_code: number }).status_code)} döndü`);
    qc.invalidateQueries({ queryKey: ["sim-conv", memberId] });
    qc.invalidateQueries({ queryKey: ["conversations"] });
    qc.invalidateQueries({ queryKey: ["inbox-summary"] });
  };
  const inbound = useMutation({
    mutationFn: (body: Omit<Inbound, "member_id" | "profile_name">) =>
      unwrap(
        api.POST("/api/v1/simulator/inbound", {
          body: { ...body, member_id: memberId, profile_name: profileName || conv.data?.full_name || "Üye" },
        }),
      ),
    onSuccess: (r) => {
      setText("");
      setListFor(null);
      after(r);
    },
    onError: (e) => toast.error(e.message),
  });
  const statusSim = useMutation({
    mutationFn: (body: Schemas["SimStatusRequest"]) => unwrap(api.POST("/api/v1/simulator/status", { body })),
    onSuccess: (r) => {
      after(r);
      toast.success("Durum bildirimi webhook'a gönderildi");
    },
    onError: (e) => toast.error(e.message),
  });

  if (conv.isPending) return <Spinner />;
  if (conv.error) {
    return conv.error instanceof ApiError && conv.error.status === 404 ? (
      <ErrorNote error={new Error("Simülatör yalnızca WHATSAPP_MOCK_MODE=true iken çalışır.")} />
    ) : (
      <ErrorNote error={conv.error} />
    );
  }
  const c = conv.data;

  // İşletme mesajlarındaki butonlara basılabilir: üye yanıtı simüle edilir
  const replyActions = (m: Msg) => {
    if (m.direction !== "OUTBOUND") return null;
    const content = m.content as Record<string, unknown>;
    if (m.type === "interactive_buttons") {
      const it = content.interactive as { action?: { buttons?: { reply: { id: string; title: string } }[] } };
      return (it.action?.buttons ?? []).map((b) => ({
        label: b.reply.title,
        run: () => inbound.mutate({ kind: "button_reply", reply_id: b.reply.id, reply_title: b.reply.title, context_wamid: m.wamid }),
      }));
    }
    if (m.type === "interactive_list") {
      const it = content.interactive as { action?: { button?: string; sections?: { title?: string; rows: Row[] }[] } };
      return [
        {
          label: it.action?.button ?? "Seçenekler",
          icon: true,
          run: () => setListFor({ msg: m, rows: it.action?.sections ?? [], button: it.action?.button ?? "Seçenekler" }),
        },
      ];
    }
    if (m.type === "template") {
      const p = (content.preview ?? {}) as { buttons?: string[] };
      const payload = content.payload as { components?: { type: string; sub_type?: string; index?: number; parameters?: { payload?: string }[] }[] };
      const tplButtons = (content.payload as { components?: unknown[] } | undefined) ? payload.components ?? [] : [];
      return (p.buttons ?? []).map((label, i) => {
        const pl = tplButtons.find((b) => b.type === "button" && b.sub_type === "quick_reply" && Number(b.index) === i)?.parameters?.[0]?.payload;
        return {
          label,
          run: () => inbound.mutate({ kind: "template_button", reply_id: pl ?? label, reply_title: label, context_wamid: m.wamid }),
        };
      });
    }
    return null;
  };

  return (
    <div className="grid gap-6 xl:grid-cols-[400px_minmax(0,1fr)]">
      <PhoneFrame
        title={c.full_name}
        subtitle={c.service_window_open ? "çevrimiçi" : fmtPhone(c.phone)}
        className="h-[640px]"
        footer={
          <form
            className="flex items-center gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (text.trim()) inbound.mutate({ kind: "text", text });
            }}
          >
            <input
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder="Üye olarak yazın"
              aria-label="Üye mesajı"
              className="h-10 min-w-0 flex-1 rounded-full bg-white px-4 text-[14px] outline-none focus:ring-2 focus:ring-[#00a884]/40"
            />
            <button
              type="submit"
              disabled={!text.trim() || inbound.isPending}
              className="grid size-10 shrink-0 place-items-center rounded-full bg-[#00a884] text-white disabled:opacity-50"
              aria-label="Gönder"
            >
              <SendHorizontal className="size-4.5" />
            </button>
          </form>
        }
      >
        <div ref={scroller} className="relative h-full space-y-1.5 overflow-y-auto">
          {c.messages.map((m) => {
            const actions = replyActions(m);
            return (
              <div key={m.id}>
                <button
                  type="button"
                  className={cn("block w-full rounded-[8px] text-left", selected?.id === m.id && "ring-2 ring-[#00a884]/50")}
                  onClick={() => setSelected(m.direction === "OUTBOUND" ? m : null)}
                  aria-label={m.direction === "OUTBOUND" ? "Mesajı seç" : undefined}
                >
                  <Bubble m={m} perspective="member" hideButtons={!!actions?.length} />
                </button>
                {actions?.length ? (
                  <div className="mt-1 flex max-w-[78%] flex-col gap-1">
                    {actions.map((a) => (
                      <button
                        key={a.label}
                        type="button"
                        disabled={inbound.isPending}
                        onClick={a.run}
                        className="flex items-center justify-center gap-1.5 rounded-[8px] bg-white px-3 py-1.5 text-[13.5px] text-[#027eb5] shadow-[0_1px_0.5px_rgba(11,20,26,0.13)] hover:bg-[#f5f6f6]"
                      >
                        {"icon" in a ? <List className="size-3.5" /> : null}
                        {a.label}
                      </button>
                    ))}
                  </div>
                ) : null}
              </div>
            );
          })}
          {!c.messages.length ? <p className="mt-20 text-center text-[13px] text-[#667781]">Henüz mesaj yok. Aşağıdan üye olarak yazın.</p> : null}
        </div>
        {listFor ? (
          <div className="absolute inset-x-0 bottom-0 z-10 max-h-[70%] overflow-y-auto rounded-t-[16px] bg-white shadow-2xl">
            <div className="flex items-center justify-between border-b border-black/8 px-4 py-3">
              <span className="font-medium">{listFor.button}</span>
              <button type="button" onClick={() => setListFor(null)} aria-label="Kapat">
                <X className="size-4.5 text-[#54656f]" />
              </button>
            </div>
            {listFor.rows.map((sec, si) => (
              <div key={si}>
                {sec.title ? <p className="px-4 pt-3 pb-1 text-[12.5px] text-[#008069]">{sec.title}</p> : null}
                {sec.rows.map((r) => (
                  <button
                    key={r.id}
                    type="button"
                    className="block w-full border-b border-black/5 px-4 py-2.5 text-left hover:bg-[#f5f6f6]"
                    onClick={() =>
                      inbound.mutate({ kind: "list_reply", reply_id: r.id, reply_title: r.title, context_wamid: listFor.msg.wamid })
                    }
                  >
                    <span className="block text-[14px]">{r.title}</span>
                    {r.description ? <span className="block text-[12.5px] text-[#667781]">{r.description}</span> : null}
                  </button>
                ))}
              </div>
            ))}
          </div>
        ) : null}
      </PhoneFrame>

      <div className="space-y-5">
        <section className="rounded-[10px] border border-rule bg-surface p-4 text-sm">
          <h2 className="font-cond text-[17px] font-semibold">{c.full_name}</h2>
          <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-ink-2">
            <span>{fmtPhone(c.phone)}</span>
            <ConsentMark optIn={c.opt_in_status} />
            <span>{c.service_window_open ? "24 saat penceresi açık" : "24 saat penceresi kapalı"}</span>
          </div>
          <label className="mt-4 block text-[13px] font-medium text-ink-2" htmlFor="sim-profile">
            WhatsApp profil adı
          </label>
          <Input id="sim-profile" className="mt-1.5 max-w-xs" value={profileName} onChange={(e) => setProfileName(e.target.value)} placeholder={c.full_name} />
          <p className="mt-3 text-[13px] text-ink-3">
            DURDUR yazarak rızanın geri çekilmesini, BAŞLAT yazarak yeniden verilmesini deneyebilirsiniz. Bot mesajlarındaki
            butonlara telefondan basın.
          </p>
        </section>

        <section className="rounded-[10px] border border-rule bg-surface p-4 text-sm">
          <h2 className="font-cond text-[17px] font-semibold">Teslim durumu</h2>
          {selected ? (
            <div className="mt-2 space-y-3">
              <p className="text-ink-2">
                Seçili mesaj: {fmtTime(selected.created_at)}, şu an <strong className="font-medium text-ink">{MSG_STATUS[selected.status] ?? selected.status}</strong>
              </p>
              {selected.wamid ? (
                <StatusControls wamid={selected.wamid} busy={statusSim.isPending} onRun={(b) => statusSim.mutate(b)} />
              ) : (
                <p className="text-ink-3">Bu mesajın WhatsApp kimliği yok.</p>
              )}
            </div>
          ) : (
            <p className="mt-2 text-ink-3">Telefonda işletmenin gönderdiği bir mesaja tıklayın; iletildi, okundu veya hata bildirimi gönderebilirsiniz.</p>
          )}
        </section>

        {lastPayload ? (
          <details className="rounded-[10px] border border-rule bg-surface p-4 text-sm">
            <summary className="cursor-pointer font-medium">Son webhook gövdesi</summary>
            <pre className="mt-3 max-h-80 overflow-auto rounded-[6px] bg-paper p-3 text-[12px] leading-relaxed">
              {JSON.stringify(lastPayload, null, 2)}
            </pre>
          </details>
        ) : null}
      </div>
    </div>
  );
}

function StatusControls({ wamid, busy, onRun }: { wamid: string; busy: boolean; onRun: (b: Schemas["SimStatusRequest"]) => void }) {
  const [st, setSt] = useState<Schemas["SimStatusRequest"]["status"]>("read");
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Select value={st} onChange={(e) => setSt(e.target.value as typeof st)} className="w-44" aria-label="Durum">
        <option value="delivered">İletildi</option>
        <option value="read">Okundu</option>
        <option value="failed">İletilemedi</option>
      </Select>
      <Button size="md" disabled={busy} onClick={() => onRun({ wamid, status: st, lifecycle: true })}>
        Durum bildir
      </Button>
    </div>
  );
}
