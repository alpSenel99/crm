"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Lock, Plus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";
import { emptyTrigger, toGraph } from "@/components/flows/model";
import { RECIPES } from "@/components/flows/recipes";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { Field, Input } from "@/components/ui/field";
import { Empty, ErrorNote, PageHeader, Spinner } from "@/components/ui/page";
import { Table, Td, Th, Tr } from "@/components/ui/table";
import { api, type Schemas, unwrap } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { cn, fmtDateTime } from "@/lib/utils";

type Flow = Schemas["FlowOut"];

function triggerText(f: Flow) {
  const t = f.trigger_config as { keywords?: string[]; button_payloads?: string[]; template_names?: string[] };
  const parts = [...(t.keywords ?? []), ...(t.button_payloads ?? []).map((b) => `[${b}]`), ...(t.template_names ?? []).map((n) => `şablon: ${n}`)];
  return parts.length ? parts.join(", ") : "—";
}

export function FlowsPage() {
  const { can } = useAuth();
  const qc = useQueryClient();
  const [creating, setCreating] = useState(false);
  const q = useQuery({ queryKey: ["flows"], queryFn: () => unwrap(api.GET("/api/v1/flows")) });
  const toggle = useMutation({
    mutationFn: (f: Flow) =>
      unwrap(api.POST("/api/v1/flows/{flow_id}/active", { params: { path: { flow_id: f.id } }, body: { active: !f.is_active } })),
    onSuccess: (f) => {
      toast.success(f.is_active ? `“${f.name}” etkinleştirildi` : `“${f.name}” durduruldu`);
      qc.invalidateQueries({ queryKey: ["flows"] });
    },
    onError: (e) => toast.error(e.message),
  });
  const manage = can("flow:manage");

  return (
    <>
      <PageHeader
        title="Karar ağaçları"
        description="Gelen mesajlara otomatik yanıt veren akışlar. Öncelik sırasıyla değerlendirilir; ilk eşleşen akış çalışır. Sistem akışları (rıza geri alma gibi) kapatılamaz."
        actions={
          manage ? (
            <Button size="sm" variant="primary" onClick={() => setCreating(true)}>
              <Plus /> Yeni akış
            </Button>
          ) : null
        }
      />
      {q.isPending ? (
        <Spinner />
      ) : q.error ? (
        <ErrorNote error={q.error} />
      ) : q.data.length === 0 ? (
        <Empty title="Henüz akış yok">Yeni bir akış oluşturup anahtar kelimeyle tetiklenecek bir karşılama kurgulayabilirsiniz.</Empty>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th className="w-16">Öncelik</Th>
              <Th>Akış</Th>
              <Th>Tetikleyici</Th>
              <Th>Durum</Th>
              <Th>Son değişiklik</Th>
            </tr>
          </thead>
          <tbody>
            {q.data.map((f) => (
              <Tr key={f.id}>
                <Td className="tabular-nums text-ink-2">{f.priority}</Td>
                <Td>
                  <Link href={`/akislar/${f.id}`} className="font-medium hover:text-compass">
                    {f.name}
                  </Link>
                  <div className="flex items-center gap-1.5 font-mono text-[11.5px] text-ink-3">
                    {f.is_system ? <Lock className="size-3" aria-label="Sistem akışı" /> : null}
                    {f.key}
                  </div>
                </Td>
                <Td className="max-w-[260px] truncate text-[13px] text-ink-2" title={triggerText(f)}>
                  {triggerText(f)}
                </Td>
                <Td>
                  <div className="flex flex-wrap items-center gap-1.5">
                    {f.is_active ? <Badge tone="consent">Etkin</Badge> : <Badge tone="outline">Pasif</Badge>}
                    {f.published_version ? (
                      <Badge tone="neutral">Sürüm {f.published_version}</Badge>
                    ) : (
                      <Badge tone="warn">Yayınlanmadı</Badge>
                    )}
                    {f.has_unpublished_changes && f.published_version ? <Badge tone="warn">Yayınlanmamış değişiklik</Badge> : null}
                    {manage && !f.is_system && f.published_version ? (
                      <Button size="sm" variant="link" disabled={toggle.isPending} onClick={() => toggle.mutate(f)}>
                        {f.is_active ? "Durdur" : "Etkinleştir"}
                      </Button>
                    ) : null}
                  </div>
                </Td>
                <Td className="whitespace-nowrap text-[13px] text-ink-2">{fmtDateTime(f.updated_at)}</Td>
              </Tr>
            ))}
          </tbody>
        </Table>
      )}
      <CreateDialog open={creating} onOpenChange={setCreating} />
    </>
  );
}

function CreateDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (v: boolean) => void }) {
  const router = useRouter();
  const [recipeKey, setRecipeKey] = useState(RECIPES[0].key);
  const recipe = RECIPES.find((r) => r.key === recipeKey) ?? RECIPES[0];
  const [name, setName] = useState(RECIPES[0].name);
  const [words, setWords] = useState(RECIPES[0].keywords.join(", "));
  const [priority, setPriority] = useState(100);
  // Virgülle ayrılmış kelimeler; büyük/küçük harf ve Türkçe karakter farkını backend zaten yok sayar.
  const keywords = [...new Set(words.split(",").map((w) => w.trim()).filter(Boolean))];

  const pick = (key: string) => {
    const r = RECIPES.find((x) => x.key === key) ?? RECIPES[0];
    setRecipeKey(r.key);
    setName(r.name);
    setWords(r.keywords.join(", "));
  };

  const create = useMutation({
    mutationFn: () => {
      const g = recipe.build(keywords);
      return unwrap(
        api.POST("/api/v1/flows", {
          body: {
            name,
            description: recipe.description || null,
            priority,
            trigger_config: { ...emptyTrigger(), keywords },
            draft_graph: toGraph(g.nodes, g.edges),
          },
        }),
      );
    },
    onSuccess: (f) => {
      toast.success("Akış oluşturuldu; metinleri düzenleyip yayınlayın");
      router.push(`/akislar/${f.id}`);
    },
    onError: (e) => toast.error(e.message),
  });

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        title="Yeni akış"
        description="Hazır bir akışla başlayın; metinleri sonra editörde değiştirirsiniz. Yayınlayıp etkinleştirene kadar üyelere ulaşmaz."
        className="w-[min(680px,calc(100vw-2rem))]"
      >
        <form
          className="flex flex-col gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            create.mutate();
          }}
        >
          <div role="radiogroup" aria-label="Nasıl başlayalım?" className="grid gap-2 sm:grid-cols-2">
            {RECIPES.map((r) => {
              const on = r.key === recipeKey;
              return (
                <button
                  key={r.key}
                  type="button"
                  role="radio"
                  aria-checked={on}
                  onClick={() => pick(r.key)}
                  className={cn(
                    "rounded-[12px] border px-3.5 py-3 text-left transition-colors",
                    on ? "border-compass bg-compass-wash/60 ring-1 ring-compass" : "border-rule bg-surface hover:border-ink-3",
                  )}
                >
                  <span className="block font-cond text-[15.5px] font-bold text-ink">{r.title}</span>
                  <span className="mt-0.5 block text-[13px] leading-snug text-ink-2">{r.summary}</span>
                </button>
              );
            })}
          </div>

          <Field label="Akış adı" htmlFor="nf-name">
            <Input id="nf-name" required value={name} onChange={(e) => setName(e.target.value)} placeholder="Örn. Etkinlik bilgi hattı" />
          </Field>
          <Field
            label="Hangi mesajla başlasın?"
            htmlFor="nf-words"
            hint="Üye bu kelimelerden birini yazınca akış başlar. Birden fazlaysa virgülle ayırın."
          >
            <Input
              id="nf-words"
              required
              value={words}
              onChange={(e) => setWords(e.target.value)}
              placeholder="Örn. etkinlik, program, toplantı"
            />
          </Field>
          <details className="group">
            <summary className="cursor-pointer text-[13px] text-ink-3 hover:text-ink">Gelişmiş</summary>
            <div className="mt-3">
              <Field label="Öncelik" hint="Aynı mesaj iki akışı başlatabiliyorsa küçük sayılı olan çalışır. 0–9 sistem akışlarına ayrılmıştır.">
                <Input type="number" min={10} max={1000} value={priority} onChange={(e) => setPriority(Number(e.target.value))} />
              </Field>
            </div>
          </details>
          <DialogFooter className="mt-1">
            <Button variant="ghost" onClick={() => onOpenChange(false)}>
              Vazgeç
            </Button>
            <Button type="submit" variant="primary" disabled={create.isPending || !name.trim() || keywords.length === 0}>
              Oluştur ve düzenle
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
