import type { Edge, Node } from "@xyflow/react";

/** Backend'in grafik biçimi React Flow ile birebir uyumlu: düğüm tipi = düğüm bileşeni anahtarı. */
export type NodeType =
  | "TRIGGER"
  | "SEND_TEXT"
  | "SEND_INTERACTIVE_BUTTONS"
  | "SEND_LIST_MENU"
  | "CONDITION"
  | "UPDATE_MEMBER_FIELD"
  | "ADD_TAG"
  | "NOTIFY_ADMIN"
  | "HANDOFF_TO_AGENT"
  | "END";

export type NodeData = Record<string, unknown> & { label?: string };
export type FlowNode = Node<NodeData, NodeType>;
export type FlowEdge = Edge;

export type Branch = { handle: string; operator: string; value?: unknown };
export type ButtonDef = { id: string; title: string };
export type RowDef = { id: string; title: string; description?: string };
export type SectionDef = { title?: string; rows: RowDef[] };

export type TriggerConfig = {
  keywords: string[];
  match: "exact_normalized" | "contains_normalized";
  button_payloads: string[];
  template_names: string[];
};

export const DEFAULT_HANDLE = "default";
export const TERMINAL: NodeType[] = ["HANDOFF_TO_AGENT", "END"];
export const WAITING: NodeType[] = ["SEND_INTERACTIVE_BUTTONS", "SEND_LIST_MENU"];

/**
 * Düğüm aileleri, Ink kuralıyla tek renkli: üst çizgi mürekkebin tonlarıyla aileyi ayırır,
 * petrol yeşili yalnızca üyeden yanıt bekleyen (açık kalan) sorularda. Aile adı her zaman metinle de yazılır.
 */
export const FAMILY: Record<NodeType, { family: string; accent: string }> = {
  TRIGGER: { family: "Başlangıç", accent: "var(--ink)" },
  SEND_TEXT: { family: "Mesaj", accent: "var(--ink-3)" },
  SEND_INTERACTIVE_BUTTONS: { family: "Soru", accent: "var(--compass)" },
  SEND_LIST_MENU: { family: "Soru", accent: "var(--compass)" },
  CONDITION: { family: "Karar", accent: "var(--ink)" },
  UPDATE_MEMBER_FIELD: { family: "Kayıt", accent: "var(--ink-3)" },
  ADD_TAG: { family: "Kayıt", accent: "var(--ink-3)" },
  NOTIFY_ADMIN: { family: "Ekip", accent: "var(--ink-2)" },
  HANDOFF_TO_AGENT: { family: "Bitiş", accent: "var(--ink-2)" },
  END: { family: "Bitiş", accent: "var(--rule)" },
};

/** Panelde görünen kutu adları. Soru ve Kaydet, motorda iki ayrı tip olsa da kullanıcıya tek kutu olarak sunulur. */
export const FALLBACK_LABELS: Record<NodeType, string> = {
  TRIGGER: "Başlangıç",
  SEND_TEXT: "Mesaj gönder",
  SEND_INTERACTIVE_BUTTONS: "Soru sor",
  SEND_LIST_MENU: "Soru sor (liste)",
  CONDITION: "Koşul",
  UPDATE_MEMBER_FIELD: "Kaydet: üye bilgisi",
  ADD_TAG: "Kaydet: etiket",
  NOTIFY_ADMIN: "Yöneticiye bildir",
  HANDOFF_TO_AGENT: "Temsilciye devret",
  END: "Bitir",
};

export type Option = { id: string; title: string; description?: string };

/** Sorunun cevapları; motorda butonlar (en fazla 3) ya da liste satırları (en fazla 10) olarak durur. */
export function optionsOf(d: NodeData): Option[] {
  if (Array.isArray(d.buttons)) return d.buttons as Option[];
  if (Array.isArray(d.sections)) return (d.sections as SectionDef[]).flatMap((s) => s.rows ?? []);
  return [];
}

export const MAX_BUTTONS = 3;
export const MAX_ROWS = 10;

/**
 * Cevap sayısına göre doğru WhatsApp biçimini seçer: 3'e kadar düğme, fazlası liste.
 * Cevap kimlikleri korunur, böylece cevaplara bağlı çıkışlar kopmaz.
 */
export function questionShape(d: NodeData, options: Option[]): { type: NodeType; data: NodeData } {
  const rest = { ...d };
  delete rest.buttons;
  delete rest.sections;
  if (options.length <= MAX_BUTTONS) {
    return {
      type: "SEND_INTERACTIVE_BUTTONS",
      data: { ...rest, buttons: options.map(({ id, title }) => ({ id, title })) },
    };
  }
  return {
    type: "SEND_LIST_MENU",
    data: { ...rest, button: str(rest.button) || "Seçenekler", sections: [{ title: "", rows: options }] },
  };
}

const str = (v: unknown) => (typeof v === "string" ? v : "");

/** Kutunun alt kenarındaki çıkışlar: koşulda dallar, soruda her cevap, ikisinde de "Diğer". */
export function exitsOf(n: FlowNode): { handle: string; text: string }[] | null {
  if (n.type === "CONDITION")
    return [...branchesOf(n.data).map((b) => ({ handle: b.handle, text: branchSummary(b) })), { handle: DEFAULT_HANDLE, text: "Diğer" }];
  if (WAITING.includes(n.type as NodeType)) {
    if (n.data.dynamic_rows) return [{ handle: DEFAULT_HANDLE, text: "Seçim yapılınca" }];
    return [...optionsOf(n.data).map((o) => ({ handle: o.id, text: o.title || "…" })), { handle: DEFAULT_HANDLE, text: "Diğer" }];
  }
  return null;
}

export const OPERATOR_LABEL: Record<string, string> = {
  equals: "eşittir",
  not_equals: "eşit değildir",
  contains: "içerir",
  in: "şunlardan biri",
  exists: "dolu",
  not_exists: "boş",
};

export const TARGET_LABEL: Record<string, string> = {
  district_admin: "İlçe yöneticisi",
  province_admin: "İl yöneticisi",
  super_admin: "Genel merkez (süper yönetici)",
};

export const FIELD_LABEL: Record<string, string> = {
  district_id: "İlçe",
  province_id: "İl",
  language: "Dil",
  membership_status: "Üyelik durumu",
  opt_in_status: "Mesaj rızası",
  role_title: "Görev unvanı",
  opt_out_timestamp: "Rıza geri alma zamanı",
};

export const DYNAMIC_LABEL: Record<string, string> = {
  districts_of_member_province: "Üyenin ilindeki ilçeler",
  provinces: "Tüm iller",
};

export function defaultData(type: NodeType): NodeData {
  switch (type) {
    case "SEND_TEXT":
      return { label: "Metin", text: "" };
    case "SEND_INTERACTIVE_BUTTONS":
      return { label: "Soru", body: "", buttons: [{ id: "evet", title: "Evet" }, { id: "hayir", title: "Hayır" }] };
    case "SEND_LIST_MENU":
      return { label: "Liste", body: "", button: "Seçenekler", sections: [{ title: "", rows: [] }], save_to: "" };
    case "CONDITION":
      return { label: "Koşul", subject: "reply.id", branches: [{ handle: "dal_1", operator: "equals", value: "" }] };
    case "UPDATE_MEMBER_FIELD":
      return { label: "Üye güncelle", updates: {} };
    case "ADD_TAG":
      return { label: "Etiketle", tags: [] };
    case "NOTIFY_ADMIN":
      return { label: "Bildirim", target: "district_admin", title: "", body: "" };
    case "HANDOFF_TO_AGENT":
      return { label: "Temsilciye devret", message: "", target: "district_admin" };
    case "END":
      return { label: "Bitir" };
    default:
      return { label: "Tetikleyici" };
  }
}

export function emptyTrigger(): TriggerConfig {
  return { keywords: [], match: "exact_normalized", button_payloads: [], template_names: [] };
}

export function toTrigger(raw: Record<string, unknown> | undefined): TriggerConfig {
  const r = raw ?? {};
  const arr = (v: unknown) => (Array.isArray(v) ? v.map(String) : []);
  return {
    keywords: arr(r.keywords),
    match: r.match === "contains_normalized" ? "contains_normalized" : "exact_normalized",
    button_payloads: arr(r.button_payloads),
    template_names: arr(r.template_names),
  };
}

export function branchesOf(d: NodeData): Branch[] {
  return Array.isArray(d.branches) ? (d.branches as Branch[]) : [];
}

export function branchSummary(b: Branch) {
  const op = OPERATOR_LABEL[b.operator] ?? b.operator;
  if (b.operator === "exists" || b.operator === "not_exists") return op;
  const v = Array.isArray(b.value) ? b.value.join(", ") : String(b.value ?? "");
  return `${op} “${v}”`;
}

/** Bağlantı etiketi: hangi cevaptan ya da koşul dalından çıktığı. */
export function edgeLabel(nodes: FlowNode[], source: string, handle?: string | null) {
  if (!handle) return undefined;
  const n = nodes.find((x) => x.id === source);
  const exit = n ? exitsOf(n)?.find((x) => x.handle === handle) : undefined;
  return exit ? exit.text : handle;
}

type RawGraph = { nodes?: unknown; edges?: unknown };

export function fromGraph(raw: RawGraph | null | undefined): { nodes: FlowNode[]; edges: FlowEdge[] } {
  const nodes: FlowNode[] = (Array.isArray(raw?.nodes) ? raw.nodes : []).map((n: Record<string, unknown>, i) => ({
    id: String(n.id),
    type: n.type as NodeType,
    position: (n.position as { x: number; y: number }) ?? { x: 0, y: i * 140 },
    data: { ...((n.data as NodeData) ?? {}) },
  }));
  const waiting = new Set(nodes.filter((n) => WAITING.includes(n.type)).map((n) => n.id));
  const edges: FlowEdge[] = (Array.isArray(raw?.edges) ? raw.edges : []).map((e: Record<string, unknown>, i) => ({
    id: String(e.id ?? `e${i}`),
    source: String(e.source),
    target: String(e.target),
    // Eski biçim: sorudan çıkan tek bağlantı tüm cevapları taşır → "Diğer" çıkışına oturur.
    sourceHandle: (e.sourceHandle as string | undefined) ?? (waiting.has(String(e.source)) ? DEFAULT_HANDLE : null),
  }));
  return { nodes, edges: decorate(nodes, edges) };
}

export function decorate(nodes: FlowNode[], edges: FlowEdge[]): FlowEdge[] {
  return edges.map((e) => ({ ...e, label: edgeLabel(nodes, e.source, e.sourceHandle) }));
}

/** React Flow'un çalışma alanlarını (seçim, ölçü) atıp backend biçimine döndürür. */
export function toGraph(nodes: FlowNode[], edges: FlowEdge[]) {
  return {
    nodes: nodes.map((n) => ({
      id: n.id,
      type: n.type,
      position: { x: Math.round(n.position.x), y: Math.round(n.position.y) },
      data: n.data,
    })),
    edges: edges.map((e) => ({
      id: e.id,
      source: e.source,
      target: e.target,
      ...(e.sourceHandle ? { sourceHandle: e.sourceHandle } : {}),
    })),
  };
}

export function nextId(prefix: string, taken: Iterable<string>) {
  const set = new Set(taken);
  let i = 1;
  while (set.has(`${prefix}${i}`)) i++;
  return `${prefix}${i}`;
}

/** Akıştaki tüm save_to anahtarları: koşul konusu önerileri için. */
export function contextKeys(nodes: FlowNode[]) {
  const keys = new Set<string>();
  for (const n of nodes) {
    const s = n.data.save_to;
    if (typeof s === "string" && s) {
      keys.add(s);
      keys.add(`${s}_title`);
    }
  }
  return [...keys];
}

/** Düğüm kartında gösterilecek kısa önizleme. */
export function preview(n: FlowNode, trigger?: TriggerConfig): string {
  const d = n.data;
  const s = (v: unknown) => (typeof v === "string" ? v : "");
  switch (n.type) {
    case "TRIGGER": {
      if (!trigger) return "";
      const parts = [
        trigger.keywords.length ? `Kelimeler: ${trigger.keywords.join(", ")}` : "",
        trigger.button_payloads.length ? `Butonlar: ${trigger.button_payloads.join(", ")}` : "",
        trigger.template_names.length ? `Şablon yanıtı: ${trigger.template_names.join(", ")}` : "",
      ].filter(Boolean);
      return parts.join(" · ") || "Tetikleyici tanımlanmadı";
    }
    case "SEND_TEXT":
      return s(d.text);
    case "SEND_INTERACTIVE_BUTTONS":
    case "SEND_LIST_MENU":
      return s(d.body);
    case "CONDITION":
      return `Kontrol: ${s(d.subject) || "—"}`;
    case "UPDATE_MEMBER_FIELD":
      return Object.entries((d.updates as Record<string, unknown>) ?? {})
        .map(([k, v]) => `${FIELD_LABEL[k] ?? k} = ${String(v)}`)
        .join(", ");
    case "ADD_TAG": {
      const add = (d.tags as string[] | undefined) ?? [];
      const rem = (d.remove_tags as string[] | undefined) ?? [];
      return [add.length ? `+ ${add.join(", ")}` : "", rem.length ? `− ${rem.join(", ")}` : "", s(d.attendance)]
        .filter(Boolean)
        .join("  ");
    }
    case "NOTIFY_ADMIN":
      return `${TARGET_LABEL[s(d.target) || "district_admin"] ?? ""}: ${s(d.title)}`;
    case "HANDOFF_TO_AGENT":
      return s(d.message) || "Sohbet temsilciye aktarılır";
    default:
      return "";
  }
}

/**
 * Basit katmanlı yerleşim: tetikleyiciden en kısa uzaklık satırı, kardeş sırası sütunu belirler.
 * Ulaşılamayan düğümler en alta dizilir.
 */
export function autoLayout(nodes: FlowNode[], edges: FlowEdge[]): FlowNode[] {
  const out = new Map<string, FlowEdge[]>();
  for (const e of edges) out.set(e.source, [...(out.get(e.source) ?? []), e]);
  const depth = new Map<string, number>();
  const order: string[] = [];
  const root = nodes.find((n) => n.type === "TRIGGER");
  const queue = root ? [root.id] : [];
  if (root) depth.set(root.id, 0);
  while (queue.length) {
    const id = queue.shift()!;
    order.push(id);
    for (const e of out.get(id) ?? []) {
      if (!depth.has(e.target)) {
        depth.set(e.target, depth.get(id)! + 1);
        queue.push(e.target);
      }
    }
  }
  const maxDepth = Math.max(0, ...depth.values());
  for (const n of nodes) {
    if (depth.has(n.id)) continue;
    depth.set(n.id, maxDepth + 1);
    order.push(n.id);
  }
  const rows = new Map<number, string[]>();
  for (const id of order) rows.set(depth.get(id)!, [...(rows.get(depth.get(id)!) ?? []), id]);
  const pos = new Map<string, { x: number; y: number }>();
  for (const [d, ids] of rows) ids.forEach((id, i) => pos.set(id, { x: (i - (ids.length - 1) / 2) * 300, y: d * 210 }));
  return nodes.map((n) => ({ ...n, position: pos.get(n.id) ?? n.position }));
}
