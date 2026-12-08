export type BtnType = "QUICK_REPLY" | "URL" | "PHONE_NUMBER";
export type Btn = { type: BtnType; text: string; url?: string; phone_number?: string; example?: string };
export type MediaFormat = "IMAGE" | "VIDEO";
export type Card = { format: MediaFormat; handle: string; mediaName?: string; body: string; buttons: Btn[] };
export type HeaderType = "NONE" | "TEXT" | MediaFormat;

export type Draft = {
  name: string;
  category: "MARKETING" | "UTILITY" | "AUTHENTICATION";
  language: string;
  headerType: HeaderType;
  headerText: string;
  headerHandle: string;
  headerMediaName?: string;
  body: string;
  footer: string;
  buttons: Btn[];
  carousel: boolean;
  cards: Card[];
  mapping: Record<string, string>;
  examples: Record<string, string>;
};

export const emptyDraft = (): Draft => ({
  name: "",
  category: "MARKETING",
  language: "tr",
  headerType: "NONE",
  headerText: "",
  headerHandle: "",
  body: "",
  footer: "Bilgilendirme almak istemiyorsanız DURDUR yazabilirsiniz.",
  buttons: [],
  carousel: false,
  cards: [],
  mapping: {},
  examples: {},
});

const VAR_RE = /\{\{\s*([a-z0-9_]+)\s*\}\}/g;

export function varsIn(text: string) {
  return [...new Set([...text.matchAll(VAR_RE)].map((m) => m[1]))];
}

/** Gövde ve metin başlığındaki adlı değişkenler (sıralı, tekrarsız). */
export function draftVars(d: Draft) {
  const header = d.headerType === "TEXT" ? varsIn(d.headerText) : [];
  return [...new Set([...header, ...varsIn(d.body)])];
}

export function fill(text: string, values: Record<string, string>) {
  return text.replace(VAR_RE, (_, v) => values[v] || `{{${v}}}`);
}

type Comp = Record<string, unknown>;

function buttonsComp(buttons: Btn[]): Comp {
  return {
    type: "BUTTONS",
    buttons: buttons.map((b) => {
      if (b.type === "URL") {
        const out: Comp = { type: "URL", text: b.text, url: b.url ?? "" };
        if ((b.url ?? "").includes("{{1}}")) out.example = [b.example ?? ""];
        return out;
      }
      if (b.type === "PHONE_NUMBER") return { type: "PHONE_NUMBER", text: b.text, phone_number: b.phone_number ?? "" };
      return { type: "QUICK_REPLY", text: b.text };
    }),
  };
}

function namedExamples(vars: string[], examples: Record<string, string>) {
  return vars.map((v) => ({ param_name: v, example: examples[v] ?? "" }));
}

/** Taslağı Meta'nın beklediği bileşen dizisine çevirir. */
export function toComponents(d: Draft): Comp[] {
  const out: Comp[] = [];
  if (!d.carousel && d.headerType !== "NONE") {
    if (d.headerType === "TEXT") {
      const hv = varsIn(d.headerText);
      const h: Comp = { type: "HEADER", format: "TEXT", text: d.headerText };
      if (hv.length) h.example = { header_text_named_params: namedExamples(hv, d.examples) };
      out.push(h);
    } else {
      out.push({ type: "HEADER", format: d.headerType, example: { header_handle: [d.headerHandle] } });
    }
  }
  const bv = varsIn(d.body);
  const body: Comp = { type: "BODY", text: d.body };
  if (bv.length) body.example = { body_text_named_params: namedExamples(bv, d.examples) };
  out.push(body);
  if (!d.carousel && d.footer.trim()) out.push({ type: "FOOTER", text: d.footer });
  if (!d.carousel && d.buttons.length) out.push(buttonsComp(d.buttons));
  if (d.carousel) {
    out.push({
      type: "CAROUSEL",
      cards: d.cards.map((c) => ({
        components: [
          { type: "HEADER", format: c.format, example: { header_handle: [c.handle] } },
          { type: "BODY", text: c.body },
          ...(c.buttons.length ? [buttonsComp(c.buttons)] : []),
        ],
      })),
    });
  }
  return out;
}

function parseButtons(comp: Comp | undefined): Btn[] {
  const list = (comp?.buttons as Comp[] | undefined) ?? [];
  return list.map((b) => ({
    type: (b.type as BtnType) ?? "QUICK_REPLY",
    text: String(b.text ?? ""),
    url: b.url as string | undefined,
    phone_number: b.phone_number as string | undefined,
    example: Array.isArray(b.example) ? String(b.example[0] ?? "") : undefined,
  }));
}

const find = (comps: Comp[], type: string) => comps.find((c) => c.type === type);

/** Kayıtlı bileşenlerden düzenlenebilir taslak üretir. */
export function fromTemplate(t: {
  name: string;
  category: Draft["category"];
  language: string;
  components: Comp[];
  variable_mapping: Record<string, unknown>;
}): Draft {
  const comps = t.components;
  const header = find(comps, "HEADER");
  const body = find(comps, "BODY");
  const carousel = find(comps, "CAROUSEL");
  const examples: Record<string, string> = {};
  for (const c of [header, body]) {
    const ex = (c?.example ?? {}) as Record<string, { param_name: string; example: string }[]>;
    for (const key of ["body_text_named_params", "header_text_named_params"])
      for (const p of ex[key] ?? []) examples[p.param_name] = p.example;
  }
  const handle = (c?: Comp) => String(((c?.example as Record<string, string[]>)?.header_handle ?? [""])[0] ?? "");
  return {
    name: t.name,
    category: t.category,
    language: t.language,
    headerType: header ? ((header.format as HeaderType) ?? "TEXT") : "NONE",
    headerText: String(header?.text ?? ""),
    headerHandle: handle(header),
    body: String(body?.text ?? ""),
    footer: String(find(comps, "FOOTER")?.text ?? ""),
    buttons: parseButtons(find(comps, "BUTTONS")),
    carousel: !!carousel,
    cards: ((carousel?.cards as { components: Comp[] }[]) ?? []).map((card) => {
      const h = find(card.components, "HEADER");
      return {
        format: (h?.format as MediaFormat) ?? "IMAGE",
        handle: handle(h),
        body: String(find(card.components, "BODY")?.text ?? ""),
        buttons: parseButtons(find(card.components, "BUTTONS")),
      };
    }),
    mapping: Object.fromEntries(Object.entries(t.variable_mapping).map(([k, v]) => [k, String(v)])),
    examples,
  };
}

/** Önizleme için render_template_preview ile aynı biçimde özet. */
export function previewOf(d: Draft) {
  const ex = d.examples;
  return {
    header: d.carousel || d.headerType === "NONE" ? undefined : d.headerType === "TEXT" ? fill(d.headerText, ex) : d.headerType,
    body: fill(d.body, ex),
    footer: d.carousel ? undefined : d.footer || undefined,
    buttons: d.carousel ? undefined : d.buttons.map((b) => b.text),
    cards: d.carousel ? d.cards.map((c) => ({ header: c.format, body: c.body, buttons: c.buttons.map((b) => b.text) })) : undefined,
  };
}
