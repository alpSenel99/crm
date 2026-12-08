"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { AudiencePreview } from "@/components/members/audience-preview";
import { cleanFilter, type MemberFilter, MemberFilterForm } from "@/components/members/filter-form";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { Field, Input } from "@/components/ui/field";
import { Empty, ErrorNote, PageHeader, Spinner } from "@/components/ui/page";
import { Table, Td, Th, Tr } from "@/components/ui/table";
import { api, type Schemas, unwrap } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useProvinces } from "@/lib/hooks";
import { fmtDate } from "@/lib/utils";

type Segment = Schemas["SegmentOut"];

export function SegmentsPage() {
  const { can } = useAuth();
  const provinces = useProvinces();
  const [editing, setEditing] = useState<Segment | "new" | null>(null);
  const q = useQuery({ queryKey: ["segments"], queryFn: () => unwrap(api.GET("/api/v1/segments")) });
  const provinceName = (id: number | null) => provinces.data?.find((p) => p.id === id)?.name;

  return (
    <>
      <PageHeader
        title="Segmentler"
        description="Kayıtlı üye filtreleri. Kampanyalarda hedef kitle olarak seçilir; sonuçları her açılışta güncel hesaplanır."
        actions={
          can("member:write") ? (
            <Button size="sm" variant="primary" onClick={() => setEditing("new")}>
              <Plus /> Yeni segment
            </Button>
          ) : null
        }
      />
      {q.isPending ? (
        <Spinner />
      ) : q.error ? (
        <ErrorNote error={q.error} />
      ) : q.data.length === 0 ? (
        <Empty
          title="Henüz segment yok"
          action={
            can("member:write") ? (
              <Button variant="primary" onClick={() => setEditing("new")}>
                Segment oluştur
              </Button>
            ) : undefined
          }
        >
          Örneğin &quot;Kadıköy, rıza veren gençlik kolları üyeleri&quot; gibi bir kitleyi kaydedip kampanyalarda tekrar kullanabilirsiniz.
        </Empty>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Segment</Th>
              <Th>Kapsam</Th>
              <Th>Son güncelleme</Th>
            </tr>
          </thead>
          <tbody>
            {q.data.map((s) => (
              <Tr key={s.id} className="cursor-pointer hover:bg-paper/70" onClick={() => setEditing(s)}>
                <Td>
                  <button type="button" className="text-left font-medium hover:text-compass">
                    {s.name}
                  </button>
                  {s.description ? <div className="text-[12.5px] text-ink-3">{s.description}</div> : null}
                </Td>
                <Td>{provinceName(s.province_id) ?? "Tüm Türkiye"}</Td>
                <Td>{fmtDate(s.updated_at)}</Td>
              </Tr>
            ))}
          </tbody>
        </Table>
      )}
      {editing ? (
        <SegmentEditor
          segment={editing === "new" ? null : editing}
          readOnly={!can("member:write")}
          onClose={() => setEditing(null)}
        />
      ) : null}
    </>
  );
}

function SegmentEditor({ segment, readOnly, onClose }: { segment: Segment | null; readOnly: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const [name, setName] = useState(segment?.name ?? "");
  const [description, setDescription] = useState(segment?.description ?? "");
  const [filter, setFilter] = useState<MemberFilter>((segment?.filters as MemberFilter) ?? {});
  const [confirmDelete, setConfirmDelete] = useState(false);
  const done = (msg: string) => {
    toast.success(msg);
    qc.invalidateQueries({ queryKey: ["segments"] });
    onClose();
  };
  const save = useMutation({
    mutationFn: () => {
      const body = { name: name.trim(), description: description.trim() || null, filters: cleanFilter(filter) };
      return segment
        ? unwrap(api.PUT("/api/v1/segments/{segment_id}", { params: { path: { segment_id: segment.id } }, body }))
        : unwrap(api.POST("/api/v1/segments", { body }));
    },
    onSuccess: () => done(segment ? "Segment güncellendi" : "Segment kaydedildi"),
  });
  const del = useMutation({
    mutationFn: () => unwrap(api.DELETE("/api/v1/segments/{segment_id}", { params: { path: { segment_id: segment!.id } } })),
    onSuccess: () => done("Segment silindi"),
  });

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent title={segment ? segment.name : "Yeni segment"} className="w-[min(920px,calc(100vw-2rem))]">
        <div className="grid gap-6 md:grid-cols-[minmax(0,1fr)_300px]">
          <fieldset disabled={readOnly} className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Segment adı" htmlFor="seg-name">
                <Input id="seg-name" value={name} onChange={(e) => setName(e.target.value)} />
              </Field>
              <Field label="Açıklama" htmlFor="seg-desc">
                <Input id="seg-desc" value={description} onChange={(e) => setDescription(e.target.value)} />
              </Field>
            </div>
            <div className="border-t border-rule-2 pt-4">
              <MemberFilterForm value={filter} onChange={setFilter} compact />
            </div>
          </fieldset>
          <div className="self-start rounded-[10px] bg-paper p-4 md:sticky md:top-0">
            <AudiencePreview filter={filter} />
          </div>
        </div>
        {save.error || del.error ? <ErrorNote error={save.error ?? del.error} className="mt-4" /> : null}
        {!readOnly ? (
          <DialogFooter className="justify-between">
            <div>
              {segment ? (
                confirmDelete ? (
                  <span className="flex items-center gap-2 text-sm">
                    Silinsin mi?
                    <Button size="sm" variant="danger" onClick={() => del.mutate()} disabled={del.isPending}>
                      Evet, sil
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => setConfirmDelete(false)}>
                      Hayır
                    </Button>
                  </span>
                ) : (
                  <Button variant="danger-outline" onClick={() => setConfirmDelete(true)}>
                    Segmenti sil
                  </Button>
                )
              ) : null}
            </div>
            <div className="flex gap-2">
              <Button variant="ghost" onClick={onClose}>
                Vazgeç
              </Button>
              <Button variant="primary" disabled={!name.trim() || save.isPending} onClick={() => save.mutate()}>
                {segment ? "Değişiklikleri kaydet" : "Segmenti kaydet"}
              </Button>
            </div>
          </DialogFooter>
        ) : null}
      </DialogContent>
    </Dialog>
  );
}
