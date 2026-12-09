"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Plus, RefreshCw, Send, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { toast } from "sonner";
import { ButtonsEditor } from "@/components/templates/buttons-editor";
import { MediaPicker } from "@/components/templates/media-picker";
import { type Draft, draftVars, emptyDraft, fromTemplate, previewOf, toComponents } from "@/components/templates/model";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox, Field, Input, Select, Textarea } from "@/components/ui/field";
import { ErrorNote, PageHeader, Section, Spinner } from "@/components/ui/page";
import { TemplateCard } from "@/components/wa/bubble";
import { PhoneFrame } from "@/components/wa/phone";
import { api, type Schemas, unwrap } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useDebounced } from "@/lib/hooks";
import { TEMPLATE_CATEGORY, TEMPLATE_STATUS } from "@/lib/labels";
import { fmtDateTime } from "@/lib/utils";

export function TemplateEditorPage() {
  const { id } = useParams<{ id: string }>();
  const isNew = id === "yeni";
  const q = useQuery({
    queryKey: ["template", id],
    queryFn: () => unwrap(api.GET("/api/v1/templates/{template_id}", { params: { path: { template_id: id } } })),
    enabled: !isNew,
  });
  if (!isNew && q.isPending) return <Spinner />;
  if (!isNew && q.error) return <ErrorNote error={q.error} />;
  return <Editor key={q.data?.updated_at ?? "new"} template={isNew ? null : (q.data ?? null)} />;
}

function Editor({ template }: { template: Schemas["TemplateOut"] | null }) {
  const { can } = useAuth();
  const router = useRouter();
  const qc = useQueryClient();
  const readOnly = !can("template:manage");
  const [initial] = useState<Draft>(() =>
    template ? fromTemplate(template as Parameters<typeof fromTemplate>[0]) : emptyDraft(),
  );
  const [d, setD] = useState<Draft>(initial);
  const set = (p: Partial<Draft>) => setD((s) => ({ ...s, ...p }));
  const vars = draftVars(d);
  const sources = useQuery({
    queryKey: ["variable-sources"],
    queryFn: () => unwrap(api.GET("/api/v1/templates/variable-sources")) as Promise<Record<string, string>>,
    staleTime: Infinity,
  });

  const body = useMemo(() => toBody(d), [d]);
  const baseline = useMemo(() => JSON.stringify(toBody(initial)), [initial]);
  const debounced = useDebounced(body, 500);
  const check = useQuery({
    queryKey: ["template-validate", debounced],
    queryFn: () => unwrap(api.POST("/api/v1/templates/validate", { body: debounced })),
    placeholderData: keepPreviousData,
    enabled: !!debounced.name || !!debounced.components.length,
  });

  const save = useMutation({
    mutationFn: () =>
      template
        ? unwrap(api.PUT("/api/v1/templates/{template_id}", { params: { path: { template_id: template.id } }, body }))
        : unwrap(api.POST("/api/v1/templates", { body })),
    onSuccess: (t) => {
      qc.invalidateQueries({ queryKey: ["templates"] });
      qc.setQueryData(["template", t.id], t);
      toast.success("Şablon kaydedildi");
      if (!template) router.replace(`/sablonlar/${t.id}`);
    },
  });
  const submit = useMutation({
    mutationFn: () =>
      unwrap(api.POST("/api/v1/templates/{template_id}/submit", { params: { path: { template_id: template!.id } } })),
    onSuccess: (t) => {
      qc.invalidateQueries({ queryKey: ["templates"] });
      qc.setQueryData(["template", t.id], t);
      toast.success("Şablon Meta onayına gönderildi");
    },
  });
  const sync = useMutation({
    mutationFn: () =>
      unwrap(api.POST("/api/v1/templates/{template_id}/sync-status", { params: { path: { template_id: template!.id } } })),
    onSuccess: (t) => {
      qc.setQueryData(["template", t.id], t);
      qc.invalidateQueries({ queryKey: ["templates"] });
      toast.success(`Durum: ${TEMPLATE_STATUS[t.status]?.label ?? t.status}`);
    },
  });

  const st = template ? TEMPLATE_STATUS[template.status] : null;
  const dirty = !template || JSON.stringify(body) !== baseline;

  return (
    <>
      <PageHeader
        back={
          <Link href="/sablonlar" className="mb-2 inline-flex items-center gap-1 text-[13px] text-ink-2 hover:text-ink">
            <ArrowLeft className="size-3.5" /> Şablonlar
          </Link>
        }
        title={template ? template.name : "Yeni şablon"}
        description={
          template ? (
            <span className="flex flex-wrap items-center gap-2">
              <Badge tone={st?.tone}>{st?.label ?? template.status}</Badge>
              <span>Son değişiklik {fmtDateTime(template.updated_at)}</span>
            </span>
          ) : (
            "Taslak olarak kaydedilir; Meta onayına ayrıca gönderilir."
          )
        }
        actions={
          readOnly ? null : (
            <>
              {template?.status === "PENDING" ? (
                <Button size="sm" onClick={() => sync.mutate()} disabled={sync.isPending}>
                  <RefreshCw /> Onay durumunu sorgula
                </Button>
              ) : null}
              {template && ["DRAFT", "REJECTED"].includes(template.status) && !dirty ? (
                <Button size="sm" onClick={() => submit.mutate()} disabled={submit.isPending || !check.data?.ok}>
                  <Send /> Meta onayına gönder
                </Button>
              ) : null}
              <Button size="sm" variant="primary" onClick={() => save.mutate()} disabled={!dirty || save.isPending || !d.name}>
                {template ? "Değişiklikleri kaydet" : "Taslağı kaydet"}
              </Button>
            </>
          )
        }
      />
      {template?.status === "REJECTED" && template.rejection_reason ? (
        <ErrorNote className="mb-4" error={new Error(`Meta reddetti: ${template.rejection_reason}`)} />
      ) : null}
      {template?.status === "APPROVED" && dirty ? (
        <p className="mb-4 rounded-[10px] border border-warn/30 bg-warn-wash px-3 py-2 text-sm text-warn">
          Onaylı bir şablonu değiştirirseniz taslağa döner ve yeniden onaya göndermeniz gerekir.
        </p>
      ) : null}
      {save.error || submit.error || sync.error ? (
        <ErrorNote className="mb-4" error={save.error ?? submit.error ?? sync.error} />
      ) : null}

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_380px]">
        <fieldset disabled={readOnly} className="min-w-0 space-y-5">
          <Section title="Temel bilgiler">
            <div className="grid gap-4 sm:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)]">
              <Field label="Şablon adı" htmlFor="t-name" hint="Küçük harf, rakam ve alt çizgi: ilce_toplanti_daveti">
                <Input
                  id="t-name"
                  value={d.name}
                  onChange={(e) => set({ name: e.target.value.toLocaleLowerCase("tr").replace(/[^a-z0-9_]/g, "_") })}
                />
              </Field>
              <Field label="Kategori" htmlFor="t-cat">
                <Select id="t-cat" value={d.category} onChange={(e) => set({ category: e.target.value as Draft["category"] })}>
                  {Object.entries(TEMPLATE_CATEGORY).map(([k, l]) => (
                    <option key={k} value={k}>
                      {l}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="Dil" htmlFor="t-lang">
                <Select id="t-lang" value={d.language} onChange={(e) => set({ language: e.target.value })}>
                  <option value="tr">Türkçe</option>
                  <option value="en">İngilizce</option>
                </Select>
              </Field>
            </div>
            <Checkbox
              className="mt-4"
              label="Kart dizisi (carousel): yatay kaydırılan 2 ila 10 görselli kart"
              checked={d.carousel}
              onChange={(e) =>
                set({
                  carousel: e.target.checked,
                  cards: e.target.checked && d.cards.length < 2 ? [newCard(), newCard()] : d.cards,
                })
              }
            />
          </Section>

          {!d.carousel ? (
            <Section title="Başlık">
              <div className="grid gap-4 sm:grid-cols-[180px_minmax(0,1fr)]">
                <Select aria-label="Başlık türü" value={d.headerType} onChange={(e) => set({ headerType: e.target.value as Draft["headerType"] })}>
                  <option value="NONE">Başlık yok</option>
                  <option value="TEXT">Metin</option>
                  <option value="IMAGE">Görsel</option>
                  <option value="VIDEO">Video</option>
                </Select>
                {d.headerType === "TEXT" ? (
                  <Input aria-label="Başlık metni" maxLength={60} value={d.headerText} onChange={(e) => set({ headerText: e.target.value })} />
                ) : d.headerType === "IMAGE" || d.headerType === "VIDEO" ? (
                  <MediaPicker
                    format={d.headerType}
                    handle={d.headerHandle}
                    name={d.headerMediaName}
                    disabled={readOnly}
                    onChange={(h, n) => set({ headerHandle: h, headerMediaName: n })}
                  />
                ) : null}
              </div>
              {d.headerType === "IMAGE" || d.headerType === "VIDEO" ? (
                <p className="mt-2 text-[13px] text-ink-3">
                  Buraya yüklenen dosya Meta incelemesi için örnektir. Gönderimde kullanılacak görseli kampanyada seçersiniz.
                </p>
              ) : null}
            </Section>
          ) : null}

          <Section title="Mesaj metni">
            <Textarea
              aria-label="Mesaj metni"
              value={d.body}
              onChange={(e) => set({ body: e.target.value })}
              className="min-h-36"
              maxLength={1024}
              placeholder="Merhaba {{uye_adi}}, {{ilce}} ilçemizde…"
            />
            <p className="mt-1.5 text-[13px] text-ink-3">
              Değişkenleri {"{{uye_adi}}"} biçiminde yazın. *kalın*, _italik_ ve ~üstü çizili~ desteklenir. {d.body.length} / 1024
            </p>
          </Section>

          {vars.length ? (
            <Section title="Değişkenler">
              <div className="space-y-3">
                <div className="hidden grid-cols-[140px_minmax(0,1fr)_minmax(0,1fr)] gap-3 text-[12.5px] text-ink-3 sm:grid">
                  <span>Değişken</span>
                  <span>Değer nereden gelecek</span>
                  <span>Meta için örnek değer</span>
                </div>
                {vars.map((v) => (
                  <div key={v} className="grid items-center gap-2 sm:grid-cols-[140px_minmax(0,1fr)_minmax(0,1fr)] sm:gap-3">
                    <code className="truncate text-[13px] text-ink-2">{`{{${v}}}`}</code>
                    <Select
                      aria-label={`${v} kaynağı`}
                      value={d.mapping[v] ?? DEFAULT_SOURCE}
                      onChange={(e) => set({ mapping: { ...d.mapping, [v]: e.target.value } })}
                    >
                      {Object.entries(sources.data ?? {}).map(([k, l]) => (
                        <option key={k} value={k}>
                          {l}
                        </option>
                      ))}
                    </Select>
                    <Input
                      aria-label={`${v} örnek değer`}
                      value={d.examples[v] ?? ""}
                      onChange={(e) => set({ examples: { ...d.examples, [v]: e.target.value } })}
                    />
                  </div>
                ))}
              </div>
            </Section>
          ) : null}

          {!d.carousel ? (
            <>
              <Section title="Alt bilgi">
                <Input aria-label="Alt bilgi" maxLength={60} value={d.footer} onChange={(e) => set({ footer: e.target.value })} />
                <p className="mt-1.5 text-[13px] text-ink-3">Pazarlama iletilerinde DURDUR seçeneğini hatırlatmanız önerilir.</p>
              </Section>
              <Section title="Butonlar">
                <ButtonsEditor value={d.buttons} onChange={(b) => set({ buttons: b })} disabled={readOnly} />
              </Section>
            </>
          ) : (
            <Section
              title={`Kartlar (${d.cards.length})`}
              actions={
                d.cards.length < 10 ? (
                  <Button size="sm" variant="ghost" onClick={() => set({ cards: [...d.cards, newCard(d.cards[0])] })}>
                    <Plus /> Kart ekle
                  </Button>
                ) : null
              }
            >
              <div className="space-y-5">
                {d.cards.map((c, i) => {
                  const setCard = (p: Partial<Draft["cards"][number]>) =>
                    set({ cards: d.cards.map((x, j) => (j === i ? { ...x, ...p } : x)) });
                  return (
                    <div key={i} className="rounded-[8px] border border-rule p-3">
                      <div className="mb-3 flex items-center justify-between">
                        <p className="text-sm font-medium">Kart {i + 1}</p>
                        {d.cards.length > 2 ? (
                          <Button size="icon" variant="ghost" aria-label={`Kart ${i + 1} sil`} onClick={() => set({ cards: d.cards.filter((_, j) => j !== i) })}>
                            <Trash2 />
                          </Button>
                        ) : null}
                      </div>
                      <div className="space-y-3">
                        <div className="grid gap-3 sm:grid-cols-[140px_minmax(0,1fr)]">
                          <Select aria-label="Kart medya türü" value={c.format} onChange={(e) => setCard({ format: e.target.value as "IMAGE" | "VIDEO" })}>
                            <option value="IMAGE">Görsel</option>
                            <option value="VIDEO">Video</option>
                          </Select>
                          <MediaPicker format={c.format} handle={c.handle} name={c.mediaName} disabled={readOnly} onChange={(h, n) => setCard({ handle: h, mediaName: n })} />
                        </div>
                        <Textarea aria-label="Kart metni" maxLength={160} value={c.body} onChange={(e) => setCard({ body: e.target.value })} className="min-h-16" />
                        <ButtonsEditor value={c.buttons} onChange={(b) => setCard({ buttons: b })} max={2} disabled={readOnly} />
                      </div>
                    </div>
                  );
                })}
                <p className="text-[13px] text-ink-3">Tüm kartlarda medya türü ve buton yapısı aynı olmalıdır.</p>
              </div>
            </Section>
          )}
        </fieldset>

        <aside className="space-y-4 xl:sticky xl:top-6 xl:self-start">
          <PhoneFrame title="Teşkilat" subtitle="İşletme hesabı" className="h-[560px]">
            {d.body || d.headerText ? (
              <div className="flex justify-start">
                <div className="max-w-[88%] rounded-[8px] rounded-tl-[2px] bg-white px-2 pt-1.5 pb-1.5 text-[14px] leading-snug text-[#111b21] shadow-[0_1px_0.5px_rgba(11,20,26,0.13)]">
                  <TemplateCard p={{ ...previewOf(d), buttons: undefined }} />
                  {!d.carousel && d.buttons.length ? (
                    <div className="-mx-2 mt-1.5 -mb-1.5 border-t border-black/8">
                      {d.buttons.map((b, i) => (
                        <p key={i} className="border-b border-black/8 py-1.5 text-center text-[13.5px] text-[#027eb5] last:border-b-0">
                          {b.text || "Buton"}
                        </p>
                      ))}
                    </div>
                  ) : null}
                </div>
              </div>
            ) : (
              <p className="mt-24 text-center text-[13px] text-[#667781]">Mesaj metnini yazdıkça önizleme burada görünür.</p>
            )}
          </PhoneFrame>
          <CheckPanel check={check.data} loading={check.isFetching} />
        </aside>
      </div>
    </>
  );
}

/** Yeni değişkenler varsayılan olarak kampanyada doldurulur. */
const DEFAULT_SOURCE = "campaign.static";

function toBody(d: Draft): Schemas["TemplateIn"] {
  return {
    name: d.name,
    category: d.category,
    language: d.language,
    parameter_format: "NAMED",
    components: toComponents(d),
    variable_mapping: Object.fromEntries(draftVars(d).map((v) => [v, d.mapping[v] ?? DEFAULT_SOURCE])),
  };
}

function newCard(like?: Draft["cards"][number]): Draft["cards"][number] {
  return {
    format: like?.format ?? "IMAGE",
    handle: "",
    body: "",
    buttons: like?.buttons.map((b) => ({ ...b, text: b.text, example: "" })) ?? [{ type: "QUICK_REPLY", text: "Katılacağım" }],
  };
}

function CheckPanel({ check, loading }: { check?: Schemas["TemplateCheckOut"]; loading: boolean }) {
  if (!check) return null;
  return (
    <div className="rounded-[12px] border border-rule bg-surface p-4 text-sm">
      <p className="flex items-center justify-between font-medium">
        {check.ok ? <span className="text-consent">Meta kurallarına uygun</span> : <span className="text-error">Düzeltilmesi gerekenler</span>}
        {loading ? <span className="text-[12px] font-normal text-ink-3">denetleniyor</span> : null}
      </p>
      {check.errors.length ? (
        <ul className="mt-2 list-disc space-y-1 pl-4 text-error">
          {check.errors.map((e) => (
            <li key={e}>{e}</li>
          ))}
        </ul>
      ) : null}
      {check.warnings.length ? (
        <ul className="mt-2 list-disc space-y-1 pl-4 text-warn">
          {check.warnings.map((e) => (
            <li key={e}>{e}</li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
