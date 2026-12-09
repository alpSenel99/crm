"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { toast } from "sonner";
import { AudiencePreview } from "@/components/members/audience-preview";
import { cleanFilter, type MemberFilter, MemberFilterForm } from "@/components/members/filter-form";
import { MediaPicker } from "@/components/templates/media-picker";
import { draftVars, fill, fromTemplate, previewOf, varsIn } from "@/components/templates/model";
import { Button } from "@/components/ui/button";
import { Field, Input, Select } from "@/components/ui/field";
import { ErrorNote, Section } from "@/components/ui/page";
import { TemplateCard } from "@/components/wa/bubble";
import { PhoneFrame } from "@/components/wa/phone";
import { api, type Schemas, unwrap } from "@/lib/api";
import { cn, fmtDate } from "@/lib/utils";

type Campaign = Schemas["CampaignOut"];
type Ev = Schemas["EventOut"];
type CardState = { media_id: string; name?: string; button_params: Record<string, string> };

const STATIC = new Set(["static", "campaign.static", "event.name", "event.date", "event.time", "event.location"]);

function eventValue(source: string, ev?: Ev) {
  if (!ev) return "";
  const d = new Date(ev.starts_at);
  if (source === "event.name") return ev.name;
  if (source === "event.location") return ev.location ?? "";
  if (source === "event.date")
    return new Intl.DateTimeFormat("tr-TR", { day: "numeric", month: "long", year: "numeric", timeZone: "Europe/Istanbul" }).format(d);
  if (source === "event.time")
    return new Intl.DateTimeFormat("tr-TR", { hour: "2-digit", minute: "2-digit", timeZone: "Europe/Istanbul" }).format(d);
  return "";
}

/** datetime-local değeri ile ISO arasında (tarayıcı saat dilimi) çeviri */
const toLocalInput = (iso?: string | null) => {
  if (!iso) return "";
  const d = new Date(iso);
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
};

export function CampaignForm({ campaign }: { campaign?: Campaign }) {
  const router = useRouter();
  const qc = useQueryClient();
  const overrides = (campaign?.media_overrides ?? {}) as {
    header_media_id?: string | null;
    button_params?: Record<string, string>;
    cards?: { media_id?: string; button_params?: Record<string, string> }[];
  };
  const [name, setName] = useState(campaign?.name ?? "");
  const [templateId, setTemplateId] = useState(campaign?.template_id ?? "");
  const [mode, setMode] = useState<"segment" | "filter">(campaign?.segment_id ? "segment" : "filter");
  const [segmentId, setSegmentId] = useState(campaign?.segment_id ?? "");
  const [filter, setFilter] = useState<MemberFilter>(
    campaign && !campaign.segment_id ? (campaign.segment_filters_snapshot as MemberFilter) : { opt_in: true },
  );
  const [values, setValues] = useState<Record<string, string>>((campaign?.variable_values as Record<string, string>) ?? {});
  const [headerMedia, setHeaderMedia] = useState<{ id: string; name?: string }>({ id: overrides.header_media_id ?? "" });
  const [buttonParams, setButtonParams] = useState<Record<string, string>>(overrides.button_params ?? {});
  const [cards, setCards] = useState<CardState[]>(
    (overrides.cards ?? []).map((c) => ({ media_id: c.media_id ?? "", button_params: c.button_params ?? {} })),
  );
  const [eventId, setEventId] = useState(campaign?.event_id ?? "");
  const [scheduledAt, setScheduledAt] = useState(toLocalInput(campaign?.scheduled_at));
  const [rate, setRate] = useState(campaign?.rate_limit_per_sec ?? 10);

  const templates = useQuery({
    queryKey: ["templates", "APPROVED"],
    queryFn: () => unwrap(api.GET("/api/v1/templates", { params: { query: { status: "APPROVED" } } })),
  });
  const segments = useQuery({ queryKey: ["segments"], queryFn: () => unwrap(api.GET("/api/v1/segments")) });
  const events = useQuery({
    queryKey: ["events", "upcoming"],
    queryFn: () => unwrap(api.GET("/api/v1/events", { params: { query: { upcoming: true } } })),
  });
  const template = templates.data?.find((t) => t.id === templateId);
  const draft = useMemo(() => (template ? fromTemplate(template as Parameters<typeof fromTemplate>[0]) : null), [template]);

  // Kampanyada doldurulması gereken değişkenler (sabit / etkinlik kaynaklı)
  const staticVars = draft
    ? draftVars(draft)
        .map((v) => [v, draft.mapping[v] ?? ""] as const)
        .filter(([, src]) => STATIC.has(src))
    : [];
  const urlButtons = (btns: { type: string; url?: string }[]) =>
    btns.map((b, i) => ({ b, i })).filter(({ b }) => b.type === "URL" && (b.url ?? "").includes("{{1}}"));

  const pickTemplate = (id: string) => {
    setTemplateId(id);
    const t = templates.data?.find((x) => x.id === id);
    const d = t ? fromTemplate(t as Parameters<typeof fromTemplate>[0]) : null;
    setCards(d?.carousel ? d.cards.map(() => ({ media_id: "", button_params: {} })) : []);
    setHeaderMedia({ id: "" });
    setButtonParams({});
  };
  const pickEvent = (id: string) => {
    setEventId(id);
    const ev = events.data?.find((e) => e.id === id);
    if (!ev || !draft) return;
    const next = { ...values };
    for (const [v, src] of Object.entries(draft.mapping)) if (src.startsWith("event.")) next[v] = eventValue(src, ev);
    setValues(next);
  };

  const body: Schemas["CampaignIn"] = {
    name: name.trim(),
    template_id: templateId,
    segment_id: mode === "segment" ? segmentId || null : null,
    filters: mode === "filter" ? cleanFilter(filter) : null,
    variable_values: Object.fromEntries(staticVars.map(([v]) => [v, values[v] ?? ""])),
    header_media_id: headerMedia.id || null,
    button_params: buttonParams,
    cards: cards.map((c) => ({ media_id: c.media_id || null, button_params: c.button_params })),
    event_id: eventId || null,
    scheduled_at: scheduledAt ? new Date(scheduledAt).toISOString() : null,
    rate_limit_per_sec: rate,
  };

  const save = useMutation({
    mutationFn: () =>
      campaign
        ? unwrap(api.PUT("/api/v1/campaigns/{campaign_id}", { params: { path: { campaign_id: campaign.id } }, body }))
        : unwrap(api.POST("/api/v1/campaigns", { body })),
    onSuccess: (c) => {
      qc.invalidateQueries({ queryKey: ["campaigns"] });
      qc.setQueryData(["campaign", c.id], c);
      qc.invalidateQueries({ queryKey: ["campaign", c.id] });
      toast.success("Kampanya taslağı kaydedildi");
      router.push(`/kampanyalar/${c.id}`);
    },
  });

  const previewValues = Object.fromEntries(
    Object.entries(draft?.mapping ?? {}).map(([v, src]) => [v, STATIC.has(src) ? values[v] || "" : draft?.examples[v] || ""]),
  );
  const preview = draft ? previewOf({ ...draft, examples: previewValues }) : null;

  return (
    <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_360px]">
      <div className="min-w-0 space-y-5">
        <Section title="Kampanya">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Kampanya adı" htmlFor="c-name" hint="Yalnızca panelde görünür">
              <Input id="c-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Ocak ilçe toplantısı daveti" />
            </Field>
            <Field
              label="Onaylı şablon"
              htmlFor="c-tpl"
              hint={templates.data && !templates.data.length ? "Henüz onaylı şablon yok" : undefined}
            >
              <Select id="c-tpl" value={templateId} onChange={(e) => pickTemplate(e.target.value)}>
                <option value="">Şablon seçin</option>
                {templates.data?.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name}
                  </option>
                ))}
              </Select>
            </Field>
          </div>
        </Section>

        <Section title="Hedef kitle">
          <div className="mb-4 inline-flex rounded-[10px] border border-rule p-0.5" role="radiogroup" aria-label="Hedef kitle seçimi">
            {(
              [
                ["filter", "Filtreyle seç"],
                ["segment", "Kayıtlı segment"],
              ] as const
            ).map(([k, l]) => (
              <button
                key={k}
                type="button"
                role="radio"
                aria-checked={mode === k}
                onClick={() => setMode(k)}
                className={cn("rounded-full px-3 py-1 text-sm", mode === k ? "bg-ink text-white" : "text-ink-2 hover:text-ink")}
              >
                {l}
              </button>
            ))}
          </div>
          <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_260px]">
            <div>
              {mode === "segment" ? (
                <Field label="Segment" htmlFor="c-seg">
                  <Select id="c-seg" value={segmentId} onChange={(e) => setSegmentId(e.target.value)}>
                    <option value="">Segment seçin</option>
                    {segments.data?.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.name}
                      </option>
                    ))}
                  </Select>
                </Field>
              ) : (
                <MemberFilterForm value={filter} onChange={setFilter} compact showSearch={false} />
              )}
            </div>
            <div className="self-start rounded-[12px] bg-paper p-4">
              {mode === "segment" ? (
                segmentId ? (
                  <AudiencePreview filter={(segments.data?.find((s) => s.id === segmentId)?.filters as MemberFilter) ?? {}} />
                ) : (
                  <p className="text-sm text-ink-3">Segment seçince kitle burada hesaplanır.</p>
                )
              ) : (
                <AudiencePreview filter={filter} />
              )}
            </div>
          </div>
        </Section>

        {draft ? (
          <Section title="İçerik">
            <div className="space-y-4">
              {events.data?.length ? (
                <Field label="İlgili etkinlik" htmlFor="c-ev" hint="Etkinlik değişkenleri seçilen etkinlikten doldurulur">
                  <Select id="c-ev" value={eventId} onChange={(e) => pickEvent(e.target.value)}>
                    <option value="">Etkinlik yok</option>
                    {events.data.map((ev) => (
                      <option key={ev.id} value={ev.id}>
                        {ev.name} ({fmtDate(ev.starts_at)})
                      </option>
                    ))}
                  </Select>
                </Field>
              ) : null}
              {staticVars.map(([v, src]) => (
                <Field key={v} label={`{{${v}}}`} htmlFor={`c-v-${v}`} hint={src.startsWith("event.") ? "Etkinlikten" : "Herkese aynı değer gider"}>
                  <Input id={`c-v-${v}`} value={values[v] ?? ""} onChange={(e) => setValues({ ...values, [v]: e.target.value })} />
                </Field>
              ))}
              {!draft.carousel && (draft.headerType === "IMAGE" || draft.headerType === "VIDEO") ? (
                <Field label={draft.headerType === "VIDEO" ? "Başlık videosu" : "Başlık görseli"}>
                  <MediaPicker
                    format={draft.headerType}
                    handle={headerMedia.id}
                    name={headerMedia.name ?? (headerMedia.id ? "Seçili medya" : undefined)}
                    onChange={(_h, n, id) => setHeaderMedia({ id, name: n })}
                  />
                </Field>
              ) : null}
              {urlButtons(draft.buttons).map(({ b, i }) => (
                <Field key={i} label={`"${(b as { text?: string }).text}" bağlantısındaki {{1}}`} htmlFor={`c-bp-${i}`} hint={b.url}>
                  <Input id={`c-bp-${i}`} value={buttonParams[String(i)] ?? ""} onChange={(e) => setButtonParams({ ...buttonParams, [String(i)]: e.target.value })} />
                </Field>
              ))}
              {draft.carousel
                ? draft.cards.map((card, ci) => (
                    <div key={ci} className="rounded-[8px] border border-rule-2 p-3">
                      <p className="mb-2 text-sm font-medium">Kart {ci + 1}: {card.body.slice(0, 40)}</p>
                      <MediaPicker
                        format={card.format}
                        handle={cards[ci]?.media_id ?? ""}
                        name={cards[ci]?.name ?? (cards[ci]?.media_id ? "Seçili medya" : undefined)}
                        onChange={(_h, n, id) => setCards(cards.map((c, j) => (j === ci ? { ...c, media_id: id, name: n } : c)))}
                      />
                      {urlButtons(card.buttons).map(({ b, i }) => (
                        <Input
                          key={i}
                          className="mt-2"
                          aria-label={`Kart ${ci + 1} bağlantı değeri`}
                          placeholder={`${b.url} için {{1}}`}
                          value={cards[ci]?.button_params[String(i)] ?? ""}
                          onChange={(e) =>
                            setCards(cards.map((c, j) => (j === ci ? { ...c, button_params: { ...c.button_params, [String(i)]: e.target.value } } : c)))
                          }
                        />
                      ))}
                    </div>
                  ))
                : null}
              {!staticVars.length && !urlButtons(draft.buttons).length && !draft.carousel && draft.headerType !== "IMAGE" && draft.headerType !== "VIDEO" ? (
                <p className="text-sm text-ink-3">Bu şablonun tüm değişkenleri üye bilgilerinden otomatik dolar.</p>
              ) : null}
            </div>
          </Section>
        ) : null}

        <Section title="Gönderim">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Zamanlama" htmlFor="c-when" hint="Boş bırakırsanız başlattığınız anda gönderilir">
              <Input id="c-when" type="datetime-local" value={scheduledAt} onChange={(e) => setScheduledAt(e.target.value)} />
            </Field>
            <Field label="Saniyede en fazla mesaj" htmlFor="c-rate" hint="Numaranın kalite puanını korumak için düşük tutun">
              <Input id="c-rate" type="number" min={1} max={80} value={rate} onChange={(e) => setRate(Number(e.target.value) || 1)} />
            </Field>
          </div>
        </Section>

        {save.error ? <ErrorNote error={save.error} /> : null}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={() => router.back()}>
            Vazgeç
          </Button>
          <Button
            variant="primary"
            disabled={!name.trim() || !templateId || (mode === "segment" && !segmentId) || save.isPending}
            onClick={() => save.mutate()}
          >
            Taslağı kaydet
          </Button>
        </div>
      </div>

      <aside className="xl:sticky xl:top-6 xl:self-start">
        <PhoneFrame title="Teşkilat" subtitle="İşletme hesabı" className="h-[520px]">
          {preview ? (
            <div className="max-w-[88%] rounded-[8px] rounded-tl-[2px] bg-white px-2 py-1.5 text-[14px] leading-snug text-[#111b21] shadow-[0_1px_0.5px_rgba(11,20,26,0.13)]">
              <TemplateCard p={{ ...preview, body: preview.body ? fill(preview.body, previewValues) : undefined }} />
              {preview.buttons?.map((b, i) => (
                <p key={i} className="-mx-2 mt-1 border-t border-black/8 pt-1.5 text-center text-[13.5px] text-[#027eb5]">
                  {b}
                </p>
              ))}
            </div>
          ) : (
            <p className="mt-24 text-center text-[13px] text-[#667781]">Şablon seçince mesaj burada görünür.</p>
          )}
        </PhoneFrame>
        {draft && varsIn(draft.body).some((v) => !STATIC.has(draft.mapping[v] ?? "")) ? (
          <p className="mt-3 text-[13px] text-ink-3">Üye bilgisinden gelen alanlar önizlemede örnek değerle gösterilir.</p>
        ) : null}
      </aside>
    </div>
  );
}
