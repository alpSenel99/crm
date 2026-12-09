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
  type ButtonDef,
  contextKeys,
  DYNAMIC_LABEL,
  FALLBACK_LABELS,
  FIELD_LABEL,
  type FlowNode,
  type NodeData,
  type NodeType,
  nextId,
  OPERATOR_LABEL,
  type RowDef,
  type SectionDef,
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
  const { node, meta, readOnly, onData, onDelete } = props;
  const t = node.type as NodeType;
  const d = node.data;
  const typeLabel = meta?.types.find((x) => x.type === t)?.label ?? FALLBACK_LABELS[t];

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
      return <ButtonsFields {...props} />;
    case "SEND_LIST_MENU":
      return <ListFields {...props} />;
    case "CONDITION":
      return <ConditionFields {...props} />;
    case "UPDATE_MEMBER_FIELD":
      return <UpdateFields {...props} />;
    case "ADD_TAG":
      return <TagFields {...props} />;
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

function BodyFields({ node, onData, withHeader }: Props & { withHeader?: boolean }) {
  const body = str(node.data.body);
  return (
    <>
      {withHeader ? (
        <Field label="Başlık (isteğe bağlı)">
          <Input value={str(node.data.header)} maxLength={MAX.header} onChange={(e) => onData({ header: e.target.value || undefined })} />
        </Field>
      ) : null}
      <Field label={<span className="flex justify-between">Soru metni <Count value={body} max={MAX.body} /></span>}>
        <Textarea rows={4} value={body} onChange={(e) => onData({ body: e.target.value })} />
      </Field>
      {withHeader ? (
        <Field label="Alt not (isteğe bağlı)">
          <Input value={str(node.data.footer)} maxLength={MAX.footer} onChange={(e) => onData({ footer: e.target.value || undefined })} />
        </Field>
      ) : null}
    </>
  );
}

function ButtonsFields(props: Props) {
  const { node, onData } = props;
  const buttons = (Array.isArray(node.data.buttons) ? node.data.buttons : []) as ButtonDef[];
  const set = (b: ButtonDef[]) => onData({ buttons: b });
  return (
    <>
      <BodyFields {...props} withHeader />
      <div className="flex flex-col gap-2">
        <span className="text-[13px] font-medium text-ink-2">Butonlar (en fazla 3)</span>
        {buttons.map((b, i) => (
          <div key={i} className="flex items-center gap-1.5">
            <Input
              className="w-[38%] font-mono text-[12.5px]"
              aria-label="Buton kimliği"
              value={b.id}
              onChange={(e) => set(buttons.map((x, j) => (j === i ? { ...x, id: e.target.value.replace(/\s/g, "_") } : x)))}
            />
            <Input
              aria-label="Buton başlığı"
              value={b.title}
              aria-invalid={b.title.length > MAX.button || undefined}
              onChange={(e) => set(buttons.map((x, j) => (j === i ? { ...x, title: e.target.value } : x)))}
            />
            <Button size="icon" variant="ghost" aria-label="Butonu kaldır" onClick={() => set(buttons.filter((_, j) => j !== i))}>
              <X />
            </Button>
          </div>
        ))}
        {buttons.length < 3 ? (
          <Button
            size="sm"
            variant="ghost"
            className="self-start"
            onClick={() => set([...buttons, { id: nextId("buton_", buttons.map((b) => b.id)), title: "" }])}
          >
            <Plus /> Buton ekle
          </Button>
        ) : null}
        <p className="text-[12.5px] text-ink-3">Kimlik koşullarda karşılaştırılır; başlık en fazla 20 karakter.</p>
      </div>
      <SaveTo {...props} />
    </>
  );
}

function ListFields(props: Props) {
  const { node, meta, onData } = props;
  const d = node.data;
  const dynamic = str(d.dynamic_rows);
  const sections = (Array.isArray(d.sections) ? d.sections : []) as SectionDef[];
  const rows = sections.flatMap((s) => s.rows ?? []);
  const setRows = (r: RowDef[]) => onData({ sections: [{ title: sections[0]?.title ?? "", rows: r }] });
  return (
    <>
      <BodyFields {...props} />
      <Field label={<span className="flex justify-between">Liste butonu <Count value={str(d.button)} max={MAX.button} /></span>}>
        <Input value={str(d.button)} onChange={(e) => onData({ button: e.target.value })} />
      </Field>
      <Field label="Seçenek kaynağı">
        <Select
          value={dynamic}
          onChange={(e) => onData({ dynamic_rows: e.target.value || undefined, sections: e.target.value ? undefined : sections })}
        >
          <option value="">Elle girilen satırlar</option>
          {(meta?.dynamic_row_sources ?? Object.keys(DYNAMIC_LABEL)).map((s) => (
            <option key={s} value={s}>
              {DYNAMIC_LABEL[s] ?? s}
            </option>
          ))}
        </Select>
      </Field>
      {dynamic ? (
        <p className="text-[12.5px] text-ink-3">
          Satırlar gönderim anında veritabanından oluşturulur; 10&apos;dan fazla seçenek sayfalanır. Seçilen kaydın kimliği saklanır.
        </p>
      ) : (
        <div className="flex flex-col gap-2">
          <Field label="Bölüm başlığı (isteğe bağlı)">
            <Input
              value={sections[0]?.title ?? ""}
              maxLength={24}
              onChange={(e) => onData({ sections: [{ title: e.target.value, rows }] })}
            />
          </Field>
          <span className="text-[13px] font-medium text-ink-2">Satırlar (1–10)</span>
          {rows.map((r, i) => (
            <div key={i} className="flex flex-col gap-1 rounded-[10px] border border-rule-2 p-2">
              <div className="flex items-center gap-1.5">
                <Input
                  className="w-[36%] font-mono text-[12.5px]"
                  aria-label="Satır kimliği"
                  value={r.id}
                  onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, id: e.target.value.replace(/\s/g, "_") } : x)))}
                />
                <Input
                  aria-label="Satır başlığı"
                  value={r.title}
                  aria-invalid={r.title.length > MAX.row || undefined}
                  onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, title: e.target.value } : x)))}
                />
                <Button size="icon" variant="ghost" aria-label="Satırı kaldır" onClick={() => setRows(rows.filter((_, j) => j !== i))}>
                  <X />
                </Button>
              </div>
              <Input
                aria-label="Satır açıklaması"
                placeholder="Açıklama (isteğe bağlı)"
                value={r.description ?? ""}
                maxLength={MAX.desc}
                onChange={(e) =>
                  setRows(rows.map((x, j) => (j === i ? { ...x, description: e.target.value || undefined } : x)))
                }
              />
            </div>
          ))}
          {rows.length < 10 ? (
            <Button
              size="sm"
              variant="ghost"
              className="self-start"
              onClick={() => setRows([...rows, { id: nextId("secenek_", rows.map((r) => r.id)), title: "" }])}
            >
              <Plus /> Satır ekle
            </Button>
          ) : null}
        </div>
      )}
      <SaveTo {...props} />
    </>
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
