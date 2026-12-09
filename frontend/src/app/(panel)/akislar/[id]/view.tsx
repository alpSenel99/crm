"use client";

import "@xyflow/react/style.css";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  addEdge,
  Background,
  type Connection,
  Controls,
  MarkerType,
  MiniMap,
  ReactFlow,
  ReactFlowProvider,
  useEdgesState,
  useNodesState,
  useReactFlow,
} from "@xyflow/react";
import { AlertTriangle, ArrowLeft, CheckCircle2, ChevronRight, LayoutGrid, Lock, Trash2, XCircle } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useMemo, useState } from "react";
import { toast } from "sonner";
import { CanvasContext, ICONS, nodeTypes } from "@/components/flows/flow-node";
import { Inspector, type NodeTypesMeta } from "@/components/flows/inspector";
import {
  autoLayout,
  DEFAULT_HANDLE,
  decorate,
  defaultData,
  FAMILY,
  type FlowEdge,
  type FlowNode,
  fromGraph,
  type NodeData,
  type NodeType,
  nextId,
  TERMINAL,
  toGraph,
  toTrigger,
  type TriggerConfig,
  WAITING,
} from "@/components/flows/model";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { Field, Input, Textarea } from "@/components/ui/field";
import { ErrorNote, Spinner } from "@/components/ui/page";
import { api, type Schemas, unwrap } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useDebounced } from "@/lib/hooks";
import { RUN_STATUS } from "@/lib/labels";
import { cn, fmtAgo } from "@/lib/utils";

type Flow = Schemas["FlowOut"];

/** Sol paletteki kutular. Soru ve Kaydet tek kutu; biçimi (düğme/liste, etiket/üye bilgisi) sağ panelde seçilir. */
const PALETTE: { type: NodeType; label: string }[] = [
  { type: "SEND_TEXT", label: "Mesaj gönder" },
  { type: "SEND_INTERACTIVE_BUTTONS", label: "Soru sor" },
  { type: "ADD_TAG", label: "Kaydet" },
  { type: "NOTIFY_ADMIN", label: "Yöneticiye bildir" },
  { type: "HANDOFF_TO_AGENT", label: "Temsilciye devret" },
  { type: "END", label: "Bitir" },
];
const ADVANCED: { type: NodeType; label: string }[] = [{ type: "CONDITION", label: "Koşul" }];

export function FlowEditorPage() {
  const { id } = useParams<{ id: string }>();
  const flow = useQuery({
    queryKey: ["flow", id],
    queryFn: () => unwrap(api.GET("/api/v1/flows/{flow_id}", { params: { path: { flow_id: id } } })),
  });
  const meta = useQuery({
    queryKey: ["flow-node-types"],
    queryFn: () => unwrap(api.GET("/api/v1/flows/node-types")) as Promise<NodeTypesMeta>,
    staleTime: Infinity,
  });
  if (flow.isPending)
    return (
      <div className="p-8">
        <Spinner />
      </div>
    );
  if (flow.error)
    return (
      <div className="p-8">
        <ErrorNote error={flow.error} />
      </div>
    );
  return (
    <ReactFlowProvider>
      <Editor key={flow.data.id} flow={flow.data} meta={meta.data} />
    </ReactFlowProvider>
  );
}

function PaletteItem({ type, label, onAdd }: { type: NodeType; label: string; onAdd: (t: NodeType) => void }) {
  const Icon = ICONS[type];
  return (
    <button
      type="button"
      onClick={() => onAdd(type)}
      className="flex items-center gap-2 rounded-[10px] border border-transparent px-2 py-1.5 text-left text-[13px] text-ink hover:border-rule hover:bg-paper"
    >
      <span className="h-4 w-[3px] shrink-0 rounded-full" style={{ background: FAMILY[type].accent }} aria-hidden />
      <Icon className="size-3.5 shrink-0 text-ink-2" aria-hidden />
      <span className="truncate">{label}</span>
    </button>
  );
}

function snapshot(nodes: FlowNode[], edges: FlowEdge[], trigger: TriggerConfig) {
  return JSON.stringify({ g: toGraph(nodes, edges), trigger });
}

function Editor({ flow, meta }: { flow: Flow; meta: NodeTypesMeta | undefined }) {
  const { can } = useAuth();
  const readOnly = !can("flow:manage");
  const qc = useQueryClient();
  const router = useRouter();
  const rf = useReactFlow<FlowNode, FlowEdge>();

  const initial = useMemo(() => fromGraph(flow.draft_graph as never), [flow.draft_graph]);
  const [nodes, setNodes, onNodesChange] = useNodesState<FlowNode>(initial.nodes);
  const [edges, setEdges, onEdgesChange] = useEdgesState<FlowEdge>(initial.edges);
  const [trigger, setTrigger] = useState<TriggerConfig>(() => toTrigger(flow.trigger_config));
  const [baseline, setBaseline] = useState(() => snapshot(initial.nodes, initial.edges, toTrigger(flow.trigger_config)));
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);

  const current = snapshot(nodes, edges, trigger);
  const dirty = current !== baseline;
  const graph = useMemo(() => toGraph(nodes, edges), [nodes, edges]);
  const graphKey = useDebounced(JSON.stringify(graph), 500);

  const check = useQuery({
    queryKey: ["flow-validate", graphKey],
    queryFn: () => unwrap(api.POST("/api/v1/flows/validate", { body: JSON.parse(graphKey) })),
    placeholderData: (prev) => prev,
  });

  const labels = useMemo(() => Object.fromEntries((meta?.types ?? []).map((t) => [t.type, t.label])), [meta]);
  const problems = useMemo(() => {
    const out: Record<string, "error" | "warning"> = {};
    for (const n of nodes) {
      const tag = `'${n.data.label || n.id}'`;
      if (check.data?.errors.some((e) => e.includes(tag))) out[n.id] = "error";
      else if (check.data?.warnings.some((w) => w.includes(tag))) out[n.id] = "warning";
    }
    return out;
  }, [nodes, check.data]);

  const shownEdges = useMemo(
    () =>
      decorate(nodes, edges).map((e) => ({
        ...e,
        markerEnd: { type: MarkerType.ArrowClosed, width: 16, height: 16 },
        labelBgPadding: [4, 2] as [number, number],
        labelStyle: { fontSize: 11 },
      })),
    [nodes, edges],
  );

  const selected = nodes.find((n) => n.id === selectedId);

  const onConnect = useCallback(
    (c: Connection) => {
      if (c.source === c.target) return;
      setEdges((es) => {
        // Tekil çıkışlı düğümde (ya da aynı koşul dalında) eski bağlantı yenisiyle değişir.
        const rest = es.filter((e) => !(e.source === c.source && (e.sourceHandle ?? null) === (c.sourceHandle ?? null)));
        return addEdge({ ...c, id: nextId("e", es.map((e) => e.id)) }, rest);
      });
    },
    [setEdges],
  );

  const retype = (type: NodeType, data: NodeData) =>
    setNodes((ns) => ns.map((n) => (n.id === selectedId ? { ...n, type, data } : n)));

  const patchData = (patch: Partial<NodeData>) =>
    setNodes((ns) => ns.map((n) => (n.id === selectedId ? { ...n, data: { ...n.data, ...patch } } : n)));

  const dropHandle = (from: string, to: string | null) => {
    if (to === null) setEdges((es) => es.filter((e) => !(e.source === selectedId && e.sourceHandle === from)));
  };

  const removeSelected = () => {
    if (!selected || selected.type === "TRIGGER") return;
    setNodes((ns) => ns.filter((n) => n.id !== selected.id));
    setEdges((es) => es.filter((e) => e.source !== selected.id && e.target !== selected.id));
    setSelectedId(null);
  };

  const addNode = (type: NodeType) => {
    const id = nextId(type === "CONDITION" ? "k" : type === "END" ? "son" : "n", nodes.map((n) => n.id));
    const anchor = selected;
    const position = anchor
      ? { x: anchor.position.x, y: anchor.position.y + 180 }
      : rf.screenToFlowPosition({ x: window.innerWidth / 2, y: window.innerHeight / 2 });
    const node: FlowNode = { id, type, position, data: defaultData(type), selected: true };
    setNodes((ns) => [...ns.map((n) => ({ ...n, selected: false })), node]);
    // Seçili düğümün boş tekil çıkışı varsa yeni düğüme otomatik bağla.
    if (
      anchor &&
      anchor.type !== "CONDITION" &&
      !TERMINAL.includes(anchor.type as NodeType) &&
      !edges.some((e) => e.source === anchor.id)
    ) {
      // Sorunun altına eklenen kutu, ayrı çıkış verilmemiş tüm cevapların yoluna ("Diğer") bağlanır.
      const sourceHandle = WAITING.includes(anchor.type as NodeType) ? DEFAULT_HANDLE : null;
      setEdges((es) => [...es, { id: nextId("e", es.map((e) => e.id)), source: anchor.id, sourceHandle, target: id }]);
    }
    setSelectedId(id);
  };

  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ["flows"] });
    qc.invalidateQueries({ queryKey: ["flow", flow.id] });
  };

  const save = useMutation({
    mutationFn: () =>
      unwrap(
        api.PUT("/api/v1/flows/{flow_id}", {
          params: { path: { flow_id: flow.id } },
          body: { draft_graph: graph, trigger_config: trigger },
        }),
      ),
    onSuccess: () => {
      setBaseline(current);
      invalidate();
    },
  });

  const publish = useMutation({
    mutationFn: async () => {
      if (dirty) await save.mutateAsync();
      return unwrap(api.POST("/api/v1/flows/{flow_id}/publish", { params: { path: { flow_id: flow.id } } }));
    },
    onSuccess: (f) => {
      toast.success(`Sürüm ${f.published_version} yayınlandı`);
      invalidate();
    },
    onError: (e) => toast.error(e.message),
  });

  const active = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/flows/{flow_id}/active", { params: { path: { flow_id: flow.id } }, body: { active: !flow.is_active } }),
      ),
    onSuccess: (f) => {
      toast.success(f.is_active ? "Akış etkinleştirildi" : "Akış durduruldu");
      invalidate();
    },
    onError: (e) => toast.error(e.message),
  });

  const remove = useMutation({
    mutationFn: () => unwrap(api.DELETE("/api/v1/flows/{flow_id}", { params: { path: { flow_id: flow.id } } })),
    onSuccess: () => {
      toast.success("Akış silindi");
      qc.invalidateQueries({ queryKey: ["flows"] });
      router.push("/akislar");
    },
    onError: (e) => toast.error(e.message),
  });

  const errors = check.data?.errors ?? [];
  const warnings = check.data?.warnings ?? [];

  return (
    <div className="flex h-[calc(100dvh-52px)] flex-col lg:h-dvh">
      {/* Üst çubuk */}
      <header className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-rule bg-surface px-4 py-2.5">
        <Link href="/akislar" className="rounded-[10px] p-1 text-ink-2 hover:bg-paper hover:text-ink" aria-label="Akış listesine dön">
          <ArrowLeft className="size-4" />
        </Link>
        <div className="min-w-0">
          <h1 className="flex items-center gap-1.5 truncate font-cond text-[19px] leading-tight font-bold">
            {flow.is_system ? <Lock className="size-3.5 text-ink-3" aria-label="Sistem akışı" /> : null}
            {flow.name}
          </h1>
          <p className="font-mono text-[11.5px] text-ink-3">
            {flow.key} · öncelik {flow.priority}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {flow.is_active ? <Badge tone="consent">Etkin</Badge> : <Badge tone="outline">Pasif</Badge>}
          {flow.published_version ? <Badge>Yayında: sürüm {flow.published_version}</Badge> : <Badge tone="warn">Yayınlanmadı</Badge>}
          {dirty ? <Badge tone="warn">Kaydedilmemiş değişiklik</Badge> : flow.has_unpublished_changes ? <Badge tone="warn">Taslak yayından farklı</Badge> : null}
          {readOnly ? <Badge tone="outline">Salt okunur</Badge> : null}
        </div>
        {!readOnly ? (
          <div className="ml-auto flex flex-wrap items-center gap-2">
            {!flow.is_system ? (
              <Button size="sm" variant="ghost" onClick={() => setConfirmDelete(true)} aria-label="Akışı sil">
                <Trash2 />
              </Button>
            ) : null}
            {!flow.is_system && flow.published_version ? (
              <Button size="sm" variant="secondary" disabled={active.isPending} onClick={() => active.mutate()}>
                {flow.is_active ? "Durdur" : "Etkinleştir"}
              </Button>
            ) : null}
            <Button
              size="sm"
              variant="secondary"
              disabled={!dirty || save.isPending}
              onClick={() =>
                save.mutate(undefined, {
                  onSuccess: () => toast.success("Taslak kaydedildi"),
                  onError: (e) => toast.error(e.message),
                })
              }
            >
              Taslağı kaydet
            </Button>
            <Button
              size="sm"
              variant="primary"
              disabled={publish.isPending || errors.length > 0 || (!dirty && !flow.has_unpublished_changes && flow.published_version > 0)}
              onClick={() => publish.mutate()}
            >
              Yayınla
            </Button>
          </div>
        ) : null}
      </header>

      <div className="flex min-h-0 flex-1">
        {/* Palet */}
        {!readOnly ? (
          <aside className="hidden w-[196px] shrink-0 overflow-y-auto border-r border-rule bg-surface p-3 md:block">
            <p className="mb-2 text-[12px] text-ink-3">
              {selected ? "Seçili düğümün altına ekle" : "Ekranın ortasına ekle"}
            </p>
            <div className="flex flex-col gap-1">
              {PALETTE.map((p) => (
                <PaletteItem key={p.type} type={p.type} label={p.label} onAdd={addNode} />
              ))}
            </div>
            <details className="group mt-3">
              <summary className="flex cursor-pointer list-none items-center gap-1 text-[12px] text-ink-3 hover:text-ink">
                <ChevronRight className="size-3.5 transition-transform group-open:rotate-90" aria-hidden />
                Gelişmiş
              </summary>
              <div className="mt-1 flex flex-col gap-1">
                {ADVANCED.map((p) => (
                  <PaletteItem key={p.type} type={p.type} label={p.label} onAdd={addNode} />
                ))}
                <p className="px-2 text-[11.5px] leading-relaxed text-ink-3">
                  Üye bilgisine ya da önceki cevaplara göre yol ayırmak için. Sorunun cevabına göre ayırmak için gerekmez.
                </p>
              </div>
            </details>
            <p className="mt-4 text-[12px] leading-relaxed text-ink-3">
              Bağlamak için bir düğümün alt noktasından diğerinin üst noktasına sürükleyin. Seçili bağlantıyı Delete tuşuyla silebilirsiniz.
            </p>
            <Button
              size="sm"
              variant="secondary"
              className="mt-3 w-full"
              onClick={() => {
                setNodes((ns) => autoLayout(ns, edges));
                requestAnimationFrame(() => rf.fitView({ padding: 0.2, maxZoom: 1, duration: 300 }));
              }}
            >
              <LayoutGrid /> Otomatik yerleştir
            </Button>
          </aside>
        ) : null}

        {/* Tuval */}
        <div className="relative min-w-0 flex-1 bg-paper">
          <CanvasContext.Provider value={{ trigger, labels, problems }}>
            <ReactFlow<FlowNode, FlowEdge>
              nodes={nodes}
              edges={shownEdges}
              nodeTypes={nodeTypes}
              onNodesChange={onNodesChange}
              onEdgesChange={onEdgesChange}
              onConnect={onConnect}
              onSelectionChange={({ nodes: sel }) => setSelectedId(sel.length === 1 ? sel[0].id : null)}
              onBeforeDelete={async ({ nodes: dn, edges: de }) => ({
                nodes: dn.filter((n) => n.type !== "TRIGGER"),
                edges: de.filter((e) => !dn.some((n) => n.type === "TRIGGER" && (e.source === n.id || e.target === n.id))),
              })}
              nodesDraggable={!readOnly}
              nodesConnectable={!readOnly}
              deleteKeyCode={readOnly ? null : ["Delete", "Backspace"]}
              fitView
              fitViewOptions={{ padding: 0.2, maxZoom: 1 }}
              minZoom={0.2}
              defaultEdgeOptions={{ type: "smoothstep" }}
              proOptions={{ hideAttribution: true }}
            >
              <Background gap={20} size={1} color="var(--rule)" />
              <Controls showInteractive={false} position="bottom-left" />
              <MiniMap pannable zoomable position="bottom-right" className="!hidden lg:!block" />
            </ReactFlow>
          </CanvasContext.Provider>
        </div>

        {/* Sağ panel */}
        <aside className="hidden w-[340px] shrink-0 overflow-y-auto border-l border-rule bg-surface p-4 md:block">
          {selected ? (
            <Inspector
              key={selected.id}
              node={selected}
              nodes={nodes}
              meta={meta}
              trigger={trigger}
              readOnly={readOnly}
              onData={patchData}
              onTrigger={setTrigger}
              onDelete={removeSelected}
              onRenameHandle={dropHandle}
              onType={retype}
            />
          ) : (
            <FlowPanel flow={flow} readOnly={readOnly} errors={errors} warnings={warnings} checking={check.isFetching} />
          )}
        </aside>
      </div>

      <Dialog open={confirmDelete} onOpenChange={setConfirmDelete}>
        <DialogContent title="Akışı sil" description="Akış ve taslağı kaldırılır. Geçmiş çalıştırma kayıtları korunur.">
          <DialogFooter className="mt-0">
            <Button variant="ghost" onClick={() => setConfirmDelete(false)}>
              Vazgeç
            </Button>
            <Button variant="danger" disabled={remove.isPending} onClick={() => remove.mutate()}>
              Akışı sil
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

function Checks({ errors, warnings, checking }: { errors: string[]; warnings: string[]; checking: boolean }) {
  return (
    <div className="flex flex-col gap-2">
      <h2 className="flex items-center gap-2 font-cond text-[16px] font-bold">
        Doğrulama {checking ? <Spinner label="" className="text-[12px]" /> : null}
      </h2>
      {errors.length === 0 && warnings.length === 0 ? (
        <p className="flex items-center gap-1.5 text-[13px] text-consent">
          <CheckCircle2 className="size-4" /> Akış yayınlanmaya hazır.
        </p>
      ) : null}
      {errors.map((e) => (
        <p key={e} className="flex gap-1.5 text-[13px] text-error">
          <XCircle className="mt-0.5 size-3.5 shrink-0" /> {e}
        </p>
      ))}
      {warnings.map((w) => (
        <p key={w} className="flex gap-1.5 text-[13px] text-warn">
          <AlertTriangle className="mt-0.5 size-3.5 shrink-0" /> {w}
        </p>
      ))}
    </div>
  );
}

function FlowPanel({
  flow,
  readOnly,
  errors,
  warnings,
  checking,
}: {
  flow: Flow;
  readOnly: boolean;
  errors: string[];
  warnings: string[];
  checking: boolean;
}) {
  const qc = useQueryClient();
  const [name, setName] = useState(flow.name);
  const [description, setDescription] = useState(flow.description ?? "");
  const [priority, setPriority] = useState(flow.priority);
  const changed = name !== flow.name || description !== (flow.description ?? "") || priority !== flow.priority;
  const save = useMutation({
    mutationFn: () =>
      unwrap(
        api.PUT("/api/v1/flows/{flow_id}", {
          params: { path: { flow_id: flow.id } },
          body: { name, description: description || null, ...(flow.is_system ? {} : { priority }) },
        }),
      ),
    onSuccess: () => {
      toast.success("Akış bilgileri kaydedildi");
      qc.invalidateQueries({ queryKey: ["flows"] });
      qc.invalidateQueries({ queryKey: ["flow", flow.id] });
    },
    onError: (e) => toast.error(e.message),
  });
  const runs = useQuery({
    queryKey: ["flow-runs", flow.id],
    queryFn: () =>
      unwrap(api.GET("/api/v1/flows/{flow_id}/runs", { params: { path: { flow_id: flow.id }, query: { limit: 10 } } })),
  });

  return (
    <div className="flex flex-col gap-6">
      <Checks errors={errors} warnings={warnings} checking={checking} />
      <form
        className="flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <h2 className="font-cond text-[16px] font-bold">Akış bilgileri</h2>
        <fieldset disabled={readOnly} className="flex flex-col gap-3">
          <Field label="Ad">
            <Input value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <Field label="Açıklama">
            <Textarea rows={3} value={description} onChange={(e) => setDescription(e.target.value)} />
          </Field>
          <Field label="Öncelik" hint={flow.is_system ? "Sistem akışının önceliği değiştirilemez." : "Küçük sayı önce değerlendirilir (10–1000)."}>
            <Input
              type="number"
              min={10}
              max={1000}
              disabled={flow.is_system}
              value={priority}
              onChange={(e) => setPriority(Number(e.target.value))}
            />
          </Field>
          {!readOnly ? (
            <Button type="submit" size="sm" variant="secondary" className="self-start" disabled={!changed || save.isPending}>
              Bilgileri kaydet
            </Button>
          ) : null}
        </fieldset>
        <p className="text-[12.5px] text-ink-3">Tetikleyiciyi düzenlemek için tuvaldeki başlangıç düğümünü seçin.</p>
      </form>
      <div className="flex flex-col gap-2">
        <h2 className="font-cond text-[16px] font-bold">Son çalıştırmalar</h2>
        {runs.isPending ? (
          <Spinner />
        ) : runs.error ? (
          <ErrorNote error={runs.error} />
        ) : runs.data.items.length === 0 ? (
          <p className="text-[13px] text-ink-3">Bu akış henüz hiç çalışmadı.</p>
        ) : (
          <ul className="flex flex-col divide-y divide-rule-2">
            {runs.data.items.map((r) => {
              const s = RUN_STATUS[r.status];
              return (
                <li key={r.id} className="flex items-center justify-between gap-2 py-1.5 text-[13px]">
                  <Link href={`/uyeler/${r.member_id}`} className="truncate text-ink-2 hover:text-compass">
                    Sürüm {r.flow_version} · {fmtAgo(r.created_at)}
                  </Link>
                  <Badge tone={s?.tone ?? "neutral"} className={cn("shrink-0")}>
                    {s?.label ?? r.status}
                  </Badge>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </div>
  );
}
