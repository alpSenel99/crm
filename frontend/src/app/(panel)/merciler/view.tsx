"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { RegionSelect } from "@/components/members/region-select";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { Checkbox, Field, Input, Textarea } from "@/components/ui/field";
import { Empty, ErrorNote, PageHeader, Spinner } from "@/components/ui/page";
import { Table, Td, Th, Tr } from "@/components/ui/table";
import { api, type Schemas, unwrap } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useDistricts, useProvinces } from "@/lib/hooks";

type Authority = Schemas["AuthorityOut"];

function Region({ p, d }: { p: number | null; d: number | null }) {
  const provinces = useProvinces();
  const districts = useDistricts(p);
  if (!p) return <span className="text-ink-3">Her yerde geçerli</span>;
  const pn = provinces.data?.find((x) => x.id === p)?.name;
  const dn = districts.data?.find((x) => x.id === d)?.name;
  return (
    <span className="whitespace-nowrap">
      {pn}
      {dn ? ` / ${dn}` : ""}
    </span>
  );
}

export function AuthoritiesPage() {
  const { can } = useAuth();
  const [editing, setEditing] = useState<Authority | "new" | null>(null);
  const list = useQuery({
    queryKey: ["authorities"],
    queryFn: () => unwrap(api.GET("/api/v1/authorities")),
  });
  const manage = can("authority:manage");

  return (
    <>
      <PageHeader
        title="Merciler"
        description="Şikâyetlerin iletileceği kurumlar. Yapay zekâ yalnızca bu listedeki e-posta adreslerini kullanır; bölgesi boş olan mercii her yerde geçerlidir."
        actions={
          manage ? (
            <Button size="sm" variant="primary" onClick={() => setEditing("new")}>
              <Plus /> Yeni mercii
            </Button>
          ) : null
        }
      />
      {list.isPending ? (
        <Spinner />
      ) : list.error ? (
        <ErrorNote error={list.error} />
      ) : list.data.length === 0 ? (
        <Empty title="Henüz mercii eklenmedi" />
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Mercii</Th>
              <Th>Kategoriler</Th>
              <Th>Bölge</Th>
            </tr>
          </thead>
          <tbody>
            {list.data.map((a) => (
              <Tr key={a.id} className="cursor-pointer hover:bg-paper/70" onClick={() => setEditing(a)}>
                <Td>
                  <div className="flex items-center gap-2 font-medium">
                    {a.name}
                    {!a.is_active ? <Badge tone="outline">Pasif</Badge> : null}
                  </div>
                  <div className="text-[12.5px] text-ink-3">{a.email}</div>
                </Td>
                <Td className="text-[13px] text-ink-2">{a.categories.length ? a.categories.join(", ") : "Tümü"}</Td>
                <Td className="text-[13px] text-ink-2">
                  <Region p={a.province_id} d={a.district_id} />
                </Td>
              </Tr>
            ))}
          </tbody>
        </Table>
      )}
      {editing ? (
        <AuthorityDialog key={editing === "new" ? "new" : editing.id} authority={editing === "new" ? null : editing} onClose={() => setEditing(null)} />
      ) : null}
    </>
  );
}

function AuthorityDialog({ authority, onClose }: { authority: Authority | null; onClose: () => void }) {
  const { me } = useAuth();
  const qc = useQueryClient();
  const categories = useQuery({
    queryKey: ["authority-categories"],
    queryFn: () => unwrap(api.GET("/api/v1/authorities/categories")),
    staleTime: Infinity,
  });
  const [name, setName] = useState(authority?.name ?? "");
  const [email, setEmail] = useState(authority?.email ?? "");
  const [picked, setPicked] = useState<string[]>(authority?.categories ?? []);
  const [notes, setNotes] = useState(authority?.notes ?? "");
  const [active, setActive] = useState(authority?.is_active ?? true);
  const [provinceId, setProvinceId] = useState<number | null>(authority ? authority.province_id : (me?.province_id ?? null));
  const [districtId, setDistrictId] = useState<number | null>(authority ? authority.district_id : (me?.district_id ?? null));
  // Bölgesiz (genel) mercii yalnızca merkez yöneticisi ekleyip düzenleyebilir.
  const isGlobal = authority != null && authority.province_id == null;
  const locked = isGlobal && me?.role !== "SUPER_ADMIN";

  const toggle = (c: string) => setPicked((cur) => (cur.includes(c) ? cur.filter((x) => x !== c) : [...cur, c]));

  const save = useMutation({
    mutationFn: async () => {
      const body = {
        name,
        email,
        categories: picked,
        notes: notes || null,
        is_active: active,
        province_id: provinceId,
        district_id: districtId,
      };
      if (!authority) return unwrap(api.POST("/api/v1/authorities", { body }));
      return unwrap(api.PATCH("/api/v1/authorities/{authority_id}", { params: { path: { authority_id: authority.id } }, body }));
    },
    onSuccess: () => {
      toast.success(authority ? "Mercii güncellendi" : "Mercii eklendi");
      qc.invalidateQueries({ queryKey: ["authorities"] });
      onClose();
    },
  });

  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent
        title={authority ? authority.name : "Yeni mercii"}
        description={
          locked
            ? "Bölgesiz mercii yalnızca merkez yöneticisi tarafından düzenlenebilir."
            : "Şikâyetler, kategorisine uyan merciin e-posta adresine iletilir."
        }
      >
        <form
          className="flex flex-col gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate();
          }}
        >
          <Field label="Kurum adı" htmlFor="a-name">
            <Input id="a-name" required minLength={2} disabled={locked} value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <Field label="E-posta" htmlFor="a-email">
            <Input id="a-email" type="email" required disabled={locked} value={email} onChange={(e) => setEmail(e.target.value)} />
          </Field>
          <Field label="Kategoriler" hint="Hiçbiri seçilmezse mercii tüm kategoriler için uygun sayılır.">
            <div className="grid grid-cols-2 gap-x-3 gap-y-1.5">
              {categories.data?.categories.map((c) => (
                <Checkbox key={c} label={c} disabled={locked} checked={picked.includes(c)} onChange={() => toggle(c)} />
              ))}
            </div>
          </Field>
          {!locked ? (
            <RegionSelect
              idPrefix="a-region"
              provinceId={provinceId}
              districtId={districtId}
              emptyLabel={me?.role === "SUPER_ADMIN" ? "Tümü (genel)" : "Tüm ilçeler"}
              allowEmpty={me?.role === "SUPER_ADMIN"}
              onChange={(p, d) => {
                setProvinceId(p);
                setDistrictId(d);
              }}
            />
          ) : null}
          <Field label="Not" htmlFor="a-notes">
            <Textarea id="a-notes" disabled={locked} value={notes} onChange={(e) => setNotes(e.target.value)} />
          </Field>
          {authority ? <Checkbox label="Mercii etkin" disabled={locked} checked={active} onChange={(e) => setActive(e.target.checked)} /> : null}
          {save.error ? <ErrorNote error={save.error} /> : null}
          <DialogFooter className="mt-1">
            <Button variant="ghost" onClick={onClose}>
              Vazgeç
            </Button>
            <Button type="submit" variant="primary" disabled={save.isPending || locked}>
              {authority ? "Kaydet" : "Merciyi ekle"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
