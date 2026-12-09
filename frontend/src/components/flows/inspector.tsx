"use client";

import { Plus, Trash2, X } from "lucide-react";
import { useId } from "react";
import { TagInput } from "@/components/members/tag-input";
import { Button } from "@/components/ui/button";
import { Checkbox, Field, Input, Select, Textarea } from "@/components/ui/field";
import { MEMBERSHIP } from "@/lib/labels";
import { cn } from "@/lib/utils";
import {
  type Branch,
  contextKeys,
  defaultData,
  DYNAMIC_LABEL,
  FALLBACK_LABELS,
  FIELD_LABEL,
  type FlowNode,
  MAX_BUTTONS,
  MAX_ROWS,
  type NodeData,
  type NodeType,
  nextId,
  OPERATOR_LABEL,
  type Option,
  optionsOf,
  questionShape,
  TARGET_LABEL,
  type TriggerConfig,
} from "./model";

export type NodeTypesMeta = {
  types: { type: string; label: string; waits_for_input: boolean }[];
  updatable_fields: string[];
  dynamic_row_sources: string[];
  admin_targets: string[];
  operators: string[];
  variables: string[];
};

type Props = {
  node: FlowNode;
  nodes: FlowNode[];
  meta: NodeTypesMeta | undefined;
  trigger: TriggerConfig;
  readOnly: boolean;
  onData: (patch: Partial<NodeData>) => void;
  onTrigger: (t: TriggerConfig) => void;
  onDelete: () => void;
  onRenameHandle: (from: string, to: string | null) => void;
  /** Kutunun motordaki tipini değiştirir (soru: düğme ↔ liste, kaydet: etiket ↔ üye bilgisi). */
  onType: (type: NodeType, data: NodeData) => void;
};

const MAX = { text: 4096, body: 1024, button: 20, row: 24, desc: 72, header: 60, footer: 60 };

function Count({ value, max }: { value: string; max: number }) {
  return (
    <span className={cn("tabular-nums", value.length > max ? "text-error" : "text-ink-3")}>
      {value.length}/{max}
    </span>
  );
}

const str = (v: unknown) => (typeof v === "string" ? v : "");
const arr = (v: unknown) => (Array.isArray(v) ? (v as string[]) : []);

export function Inspector(props: Props) {
  const { node, readOnly, onData, onDelete } = props;
  const t = node.type as NodeType;
  const d = node.data;
  const typeLabel = FALLBACK_LABELS[t];

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-start justify-between gap-2">
        <div>
          <p className="text-[12px] text-ink-3">{typeLabel}</p>
          <p className="font-mono text-[11px] text-ink-3">{node.id}</p>
        </div>
        {!readOnly && t !== "TRIGGER" ? (
          <Button size="sm" variant="danger-outline" onClick={onDelete}>
            <Trash2 /> Sil
          </Button>
        ) : null}
      </div>
      <fieldset disabled={readOnly} className="flex min-w-0 flex-col gap-4">
        <Field label="Düğüm adı" hint="Yalnızca panelde görünür; üyeye gönderilmez.">
          <Input value={str(d.label)} onChange={(e) => onData({ label: e.target.value })} />
        </Field>
        <Body {...props} />
      </fieldset>
    </div>
  );
}

function Body(props: Props) {
  const { node } = props;
  switch (node.type) {
    case "TRIGGER":
      return <TriggerFields {...props} />;
    case "SEND_TEXT":
      return <TextFields {...props} />;
    case "SEND_INTERACTIVE_BUTTONS":
    case "SEND_LIST_MENU":
      return <QuestionFields {...props} />;
    case "CONDITION":
      return <ConditionFields {...props} />;
    case "UPDATE_MEMBER_FIELD":
      return (
        <>
          <RecordSwitch {...props} />
          <UpdateFields {...props} />
        </>
      );
    case "ADD_TAG":
      return (
        <>
          <RecordSwitch {...props} />
          <TagFields {...props} />
        </>
      );
    case "NOTIFY_ADMIN":
      return <NotifyFields {...props} />;
    case "HANDOFF_TO_AGENT":
      return <HandoffFields {...props} />;
    default:
      return <p className="text-sm text-ink-2">Akış bu noktada sona erer. Açık bir sohbet varsa bot yanıtları durur.</p>;
  }
}

function Vars({ meta, nodes }: { meta: NodeTypesMeta | undefined; nodes: FlowNode[] }) {
  const ctx = contextKeys(nodes).map((k) => `{{context.${k}}}`);
  const list = [...(meta?.variables ?? []).filter((v) => !v.includes("<")), ...ctx];
  return (
    <p className="text-[12.5px] leading-relaxed text-ink-3">
      Kullanılabilir değişkenler: {list.map((v, i) => (
        <span key={v}>
          <code className="rounded bg-paper px-1 text-ink-2">{v}</code>
          {i < list.length - 1 ? " " : ""}
        </span>
      ))}
    </p>
  );
}

function TriggerFields({ trigger, onTrigger }: Props) {
  const set = (p: Partial<TriggerConfig>) => onTrigger({ ...trigger, ...p });
  return (
    <>
      <Field label="Anahtar kelimeler" hint="Büyük/küçük harf ve Türkçe karakter farkı gözetilmez.">
        <TagInput value={trigger.keywords} onChange={(keywords) => set({ keywords })} placeholder="Örn. merhaba" />
      </Field>
      <Field label="Eşleşme">
        <Select value={trigger.match} onChange={(e) => set({ match: e.target.value as TriggerConfig["match"] })}>
          <option value="exact_normalized">Mesajın tamamı kelimeyle aynı olmalı</option>
          <option value="contains_normalized">Mesaj kelimeyi içeriyorsa yeter</option>
        </Select>
      </Field>
      <Field label="Şablon butonu yükleri" hint="Kampanya şablonundaki hızlı yanıt butonunun metni ya da yükü.">
        <TagInput value={trigger.button_payloads} onChange={(button_payloads) => set({ button_payloads })} />
      </Field>
      <Field label="Şablona verilen yanıtlar" hint="Bu şablonla gönderilmiş mesaja gelen her yanıt akışı başlatır.">
        <TagInput value={trigger.template_names} onChange={(template_names) => set({ template_names })} />
      </Field>
    </>
  );
}

function TextFields({ node, nodes, meta, onData }: Props) {
  const text = str(node.data.text);
  return (
    <>
      <Field label={<span className="flex justify-between">Mesaj metni <Count value={text} max={MAX.text} /></span>}>
        <Textarea rows={7} value={text} onChange={(e) => onData({ text: e.target.value })} />
      </Field>
      <Vars meta={meta} nodes={nodes} />
    </>
  );
}

function SaveTo({ node, onData }: Props) {
  return (
    <Field
      label="Yanıtı sakla"
      hint={
        str(node.data.save_to)
          ? `Seçim {{context.${str(node.data.save_to)}}} olarak saklanır; başlığı ${str(node.data.save_to)}_title.`
          : "Koşullarda kullanmak için bir ad verin (örn. secim)."
      }
    >
      <Input
        value={str(node.data.save_to)}
        onChange={(e) => onData({ save_to: e.target.value.replace(/[^a-z0-9_]/gi, "_").toLowerCase() })}
        placeholder="secim"
      />
    </Field>
  );
}

function QuestionFields(props: Props) {
  const { node, meta, onData, onType, onRenameHandle } = props;
  const d = node.data;
  const dynamic = str(d.dynamic_rows);
  const options = optionsOf(d);
  const asList = node.type === "SEND_LIST_MENU";
  const titleMax = options.length <= MAX_BUTTONS ? MAX.button : MAX.row;
  const body = str(d.body);
  const setOptions = (opts: Option[]) => {
    const next = questionShape(d, opts);
    onType(next.type, next.data);
  };
  const setSource = (src: string) => {
    if (src) {
      const rest = { ...d };
      delete rest.buttons;
      delete rest.sections;
      onType("SEND_LIST_MENU", { ...rest, button: str(d.button) || "Seçin", dynamic_rows: src });
    } else {
      const rest = { ...d };
      delete rest.dynamic_rows;
      const next = questionShape(rest, [
        { id: "evet", title: "Evet" },
        { id: "hayir", title: "Hayır" },
      ]);
      onType(next.type, next.data);
    }
  };

  return (
    <>
      <Field label={<span className="flex justify-between">Soru <Count value={body} max={MAX.body} /></span>}>
        <Textarea rows={4} value={body} placeholder="Örn. Toplantımıza katılabilecek misiniz?" onChange={(e) => onData({ body: e.target.value })} />
      </Field>

      <Field label="Cevaplar">
        <Select value={dynamic} onChange={(e) => setSource(e.target.value)}>
          <option value="">Cevapları ben yazacağım</option>
          {(meta?.dynamic_row_sources ?? Object.keys(DYNAMIC_LABEL)).map((src) => (
            <option key={src} value={src}>
              {DYNAMIC_LABEL[src] ?? src} (otomatik liste)
            </option>
          ))}
        </Select>
      </Field>

      {dynamic ? (
        <p className="text-[12.5px] text-ink-3">
          Seçenekler gönderim anında hazırlanır; 10&apos;dan fazlası sayfalara bölünür. Üye seçim yapınca akış &quot;Seçim yapılınca&quot;
          çıkışından devam eder.
        </p>
      ) : (
        <div className="flex flex-col gap-1.5">
          {options.map((o, i) => (
            <div key={o.id} className="flex items-center gap-1.5">
              <Input
                aria-label={`${i + 1}. cevap`}
                value={o.title}
                placeholder={`${i + 1}. cevap`}
                aria-invalid={o.title.length > titleMax || undefined}
                onChange={(e) => setOptions(options.map((x, j) => (j === i ? { ...x, title: e.target.value } : x)))}
              />
              <Button
                size="icon"
                variant="ghost"
                aria-label="Cevabı kaldır"
                disabled={options.length <= 1}
                onClick={() => {
                  onRenameHandle(o.id, null);
                  setOptions(options.filter((_, j) => j !== i));
                }}
              >
                <X />
              </Button>
            </div>
          ))}
          {options.length < MAX_ROWS ? (
            <Button
              size="sm"
              variant="ghost"
              className="self-start"
              onClick={() => setOptions([...options, { id: nextId("cevap_", options.map((o) => o.id)), title: "" }])}
            >
              <Plus /> Cevap ekle
            </Button>
          ) : null}
          <p className="text-[12.5px] text-ink-3">
            {asList
              ? `3'ten fazla cevap olduğu için üyeye liste olarak gider. Her cevap en fazla ${MAX.row} karakter.`
              : `Üyeye düğme olarak gider; her düğme en fazla ${MAX.button} karakter. 3'ten fazla cevap eklerseniz kendiliğinden listeye döner.`}
          </p>
        </div>
      )}

      {asList ? (
        <Field label={<span className="flex justify-between">Liste düğmesinin yazısı <Count value={str(d.button)} max={MAX.button} /></span>}>
          <Input value={str(d.button)} onChange={(e) => onData({ button: e.target.value })} />
        </Field>
      ) : null}

      <p className="rounded-[10px] border border-rule bg-paper-2 px-3 py-2 text-[12.5px] leading-relaxed text-ink-2">
        Kutunun altında her cevabın kendi noktası var. Oradan sürükleyip o cevap gelince ne olacağını bağlayın. Bağlamadığınız cevaplar
        &quot;Diğer&quot; noktasından devam eder.
      </p>

      <details className="group rounded-[10px] border border-rule">
        <summary className="cursor-pointer px-3 py-2 text-[13px] font-semibold text-ink-2">Gelişmiş</summary>
        <div className="flex flex-col gap-3 border-t border-rule px-3 py-3">
          {!asList ? (
            <>
              <Field label="Başlık (isteğe bağlı)">
                <Input value={str(d.header)} maxLength={MAX.header} onChange={(e) => onData({ header: e.target.value || undefined })} />
              </Field>
              <Field label="Alt not (isteğe bağlı)">
                <Input value={str(d.footer)} maxLength={MAX.footer} onChange={(e) => onData({ footer: e.target.value || undefined })} />
              </Field>
            </>
          ) : null}
          <SaveTo {...props} />
          {!dynamic && options.length ? (
            <p className="text-[12px] text-ink-3">
              Koşullarda kullanılan cevap kimlikleri: <span className="font-mono">{options.map((o) => o.id).join(", ")}</span>
            </p>
          ) : null}
        </div>
      </details>
    </>
  );
}

const RECORD_KINDS: { type: NodeType; label: string }[] = [
  { type: "ADD_TAG", label: "Etiket ve katılım" },
  { type: "UPDATE_MEMBER_FIELD", label: "Üye bilgisi" },
];

/** Kaydet kutusu: etiketlemek mi, üyenin bir bilgisini değiştirmek mi? */
function RecordSwitch({ node, onType }: Props) {
  return (
    <div role="radiogroup" aria-label="Neyi kaydedelim?" className="grid grid-cols-2 gap-1 rounded-[10px] bg-paper-3 p-1">
      {RECORD_KINDS.map((k) => {
        const on = node.type === k.type;
        return (
          <button
            key={k.type}
            type="button"
            role="radio"
            aria-checked={on}
            onClick={() => !on && onType(k.type, { ...defaultData(k.type), label: node.data.label })}
            className={cn(
              "rounded-[8px] px-2 py-1.5 text-[13px] font-semibold",
              on ? "bg-surface text-ink shadow-[0_1px_2px_oklch(20%_0_0/0.08)]" : "text-ink-3 hover:text-ink",
            )}
          >
            {k.label}
          </button>
        );
      })}
    </div>
  );
}

function ConditionFields({ node, nodes, meta, onData, onRenameHandle }: Props) {
  const listId = useId();
  const branches = (Array.isArray(node.data.branches) ? node.data.branches : []) as Branch[];
  const set = (b: Branch[]) => onData({ branches: b });
  const subjects = [
    "reply.id",
    "reply.text",
    ...contextKeys(nodes).map((k) => `context.${k}`),
    "member.membership_status",
    "member.role_title",
    "member.language",
    "member.district_id",
    "member.province_id",
    "member.opt_in_status",
  ];
  return (
    <>
      <Field label="Neyi kontrol etsin?" hint="reply.* son yanıt, context.* akışta saklanan değer, member.* üye kaydı.">
        <Input list={listId} value={str(node.data.subject)} onChange={(e) => onData({ subject: e.target.value })} />
        <datalist id={listId}>
          {subjects.map((s) => (
            <option key={s} value={s} />
          ))}
        </datalist>
      </Field>
      <div className="flex flex-col gap-2">
        <span className="text-[13px] font-medium text-ink-2">Dallar (yukarıdan aşağı ilk eşleşen seçilir)</span>
        {branches.map((b, i) => {
          const noValue = b.operator === "exists" || b.operator === "not_exists";
          const val = Array.isArray(b.value) ? (b.value as string[]).join(", ") : str(b.value);
          return (
            <div key={b.handle} className="flex flex-col gap-1.5 rounded-[10px] border border-rule-2 p-2">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-[11.5px] text-ink-3">çıkış: {b.handle}</span>
                <Button
                  size="icon"
                  variant="ghost"
                  aria-label="Dalı kaldır"
                  onClick={() => {
                    set(branches.filter((_, j) => j !== i));
                    onRenameHandle(b.handle, null);
                  }}
                >
                  <X />
                </Button>
              </div>
              <div className="flex gap-1.5">
                <Select
                  className="w-[44%]"
                  aria-label="Operatör"
                  value={b.operator}
                  onChange={(e) => {
                    const operator = e.target.value;
                    const value = operator === "in" ? val.split(",").map((s) => s.trim()).filter(Boolean) : val;
                    set(branches.map((x, j) => (j === i ? { ...x, operator, value } : x)));
                  }}
                >
                  {(meta?.operators ?? Object.keys(OPERATOR_LABEL)).map((o) => (
                    <option key={o} value={o}>
                      {OPERATOR_LABEL[o] ?? o}
                    </option>
                  ))}
                </Select>
                {noValue ? null : (
                  <Input
                    aria-label="Karşılaştırılacak değer"
                    placeholder={b.operator === "in" ? "virgülle ayırın" : "değer"}
                    value={val}
                    onChange={(e) => {
                      const value =
                        b.operator === "in" ? e.target.value.split(",").map((s) => s.trimStart()) : e.target.value;
                      set(branches.map((x, j) => (j === i ? { ...x, value } : x)));
                    }}
                  />
                )}
              </div>
            </div>
          );
        })}
        <Button
          size="sm"
          variant="ghost"
          className="self-start"
          onClick={() =>
            set([...branches, { handle: nextId("dal_", branches.map((b) => b.handle)), operator: "equals", value: "" }])
          }
        >
          <Plus /> Dal ekle
        </Button>
        <p className="text-[12.5px] text-ink-3">Hiçbir dal eşleşmezse &quot;Diğer&quot; çıkışı izlenir.</p>
      </div>
    </>
  );
}

function FieldValue({ field, value, onChange }: { field: string; value: unknown; onChange: (v: unknown) => void }) {
  if (field === "opt_in_status")
    return (
      <Select value={String(value)} onChange={(e) => onChange(e.target.value === "true")}>
        <option value="true">Rıza var</option>
        <option value="false">Rıza yok</option>
      </Select>
    );
  if (field === "membership_status")
    return (
      <Select value={str(value)} onChange={(e) => onChange(e.target.value)}>
        {Object.entries(MEMBERSHIP).map(([k, v]) => (
          <option key={k} value={k}>
            {v}
          </option>
        ))}
      </Select>
    );
  return (
    <Input
      value={value == null ? "" : String(value)}
      placeholder={field.endsWith("_id") ? "{{context.secim}}" : ""}
      onChange={(e) => onChange(e.target.value)}
    />
  );
}

function UpdateFields({ node, meta, onData }: Props) {
  const updates = (node.data.updates as Record<string, unknown>) ?? {};
  const fields = meta?.updatable_fields ?? Object.keys(FIELD_LABEL).filter((f) => f !== "opt_out_timestamp");
  const free = fields.filter((f) => !(f in updates));
  const set = (u: Record<string, unknown>) => onData({ updates: u });
  return (
    <div className="flex flex-col gap-2">
      <span className="text-[13px] font-medium text-ink-2">Güncellenecek alanlar</span>
      {Object.entries(updates).map(([k, v]) => (
        <div key={k} className="flex flex-col gap-1 rounded-[10px] border border-rule-2 p-2">
          <div className="flex items-center justify-between">
            <span className="text-[13px]">{FIELD_LABEL[k] ?? k}</span>
            <Button
              size="icon"
              variant="ghost"
              aria-label="Alanı kaldır"
              onClick={() => set(Object.fromEntries(Object.entries(updates).filter(([x]) => x !== k)))}
            >
              <X />
            </Button>
          </div>
          <FieldValue field={k} value={v} onChange={(nv) => set({ ...updates, [k]: nv })} />
        </div>
      ))}
      {free.length ? (
        <Select
          aria-label="Alan ekle"
          value=""
          onChange={(e) => {
            const f = e.target.value;
            if (f) set({ ...updates, [f]: f === "opt_in_status" ? true : f === "membership_status" ? "ACTIVE" : "" });
          }}
        >
          <option value="">+ Alan ekle…</option>
          {free.map((f) => (
            <option key={f} value={f}>
              {FIELD_LABEL[f] ?? f}
            </option>
          ))}
        </Select>
      ) : null}
      <p className="text-[12.5px] text-ink-3">
        İl/ilçe için listeden saklanan seçimi kullanın, örn. <code>{"{{context.ilce}}"}</code>. Rıza değişikliği KVKK kaydına işlenir.
      </p>
    </div>
  );
}

function TagFields({ node, onData }: Props) {
  const d = node.data;
  return (
    <>
      <Field label="Eklenecek etiketler">
        <TagInput value={arr(d.tags)} onChange={(tags) => onData({ tags })} />
      </Field>
      <Field label="Çıkarılacak etiketler">
        <TagInput value={arr(d.remove_tags)} onChange={(remove_tags) => onData({ remove_tags: remove_tags.length ? remove_tags : undefined })} />
      </Field>
      <Field label="İlgi alanını yanıttan ekle" hint="Örn. context.ilgi_title — saklanan seçimin başlığı üyenin ilgi alanlarına eklenir.">
        <Input value={str(d.add_interest_from)} onChange={(e) => onData({ add_interest_from: e.target.value || undefined })} />
      </Field>
      <Field label="Etkinlik katılımı">
        <Select value={str(d.attendance)} onChange={(e) => onData({ attendance: e.target.value || undefined })}>
          <option value="">İşaretleme</option>
          <option value="GOING">Katılacak</option>
          <option value="NOT_GOING">Katılmayacak</option>
        </Select>
      </Field>
    </>
  );
}

function TargetSelect({ value, meta, onChange }: { value: string; meta: NodeTypesMeta | undefined; onChange: (v: string) => void }) {
  return (
    <Select value={value || "district_admin"} onChange={(e) => onChange(e.target.value)}>
      {(meta?.admin_targets ?? Object.keys(TARGET_LABEL)).map((t) => (
        <option key={t} value={t}>
          {TARGET_LABEL[t] ?? t}
        </option>
      ))}
    </Select>
  );
}

function NotifyFields({ node, nodes, meta, onData }: Props) {
  const d = node.data;
  return (
    <>
      <Field label="Kime" hint="Üyenin bölgesindeki yönetici; bulunamazsa bir üst kademeye gider.">
        <TargetSelect value={str(d.target)} meta={meta} onChange={(target) => onData({ target })} />
      </Field>
      <Field label="Görev başlığı">
        <Input value={str(d.title)} onChange={(e) => onData({ title: e.target.value })} />
      </Field>
      <Field label="Açıklama">
        <Textarea rows={3} value={str(d.body)} onChange={(e) => onData({ body: e.target.value })} />
      </Field>
      <Checkbox
        label="Gönüllü başvurusu da oluştur"
        checked={Boolean(d.create_volunteer_application)}
        onChange={(e) => onData({ create_volunteer_application: e.target.checked || undefined })}
      />
      <Vars meta={meta} nodes={nodes} />
    </>
  );
}

function HandoffFields({ node, nodes, meta, onData }: Props) {
  const d = node.data;
  return (
    <>
      <Field label="Üyeye gidecek mesaj" hint="Boş bırakılırsa mesaj gönderilmez, sohbet sessizce aktarılır.">
        <Textarea rows={3} value={str(d.message)} onChange={(e) => onData({ message: e.target.value })} />
      </Field>
      <Field label="Sohbet kime atansın">
        <TargetSelect value={str(d.target ?? d.assign_to)} meta={meta} onChange={(target) => onData({ target, assign_to: undefined })} />
      </Field>
      <Vars meta={meta} nodes={nodes} />
    </>
  );
}
