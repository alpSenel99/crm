"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { DialogFooter } from "@/components/ui/dialog";
import { Checkbox, Field, Input, Select, Textarea } from "@/components/ui/field";
import { ErrorNote } from "@/components/ui/page";
import type { Schemas } from "@/lib/api";
import { useFacets, useNeighborhoods, useRegionLock } from "@/lib/hooks";
import { MEMBERSHIP } from "@/lib/labels";
import { RegionSelect } from "./region-select";
import { TagInput } from "./tag-input";

type Member = Schemas["MemberOut"];
export type MemberFormValues = {
  full_name: string;
  phone: string;
  province_id: number | null;
  district_id: number | null;
  neighborhood: string;
  membership_status: Schemas["MembershipStatus"];
  membership_no: string;
  membership_date: string;
  role_title: string;
  interests: string[];
  tags: string[];
  opt_in_status: boolean;
  consent_note: string;
};

/** Üye ekleme ve düzenleme formu. Rıza düzenlemede değiştirilmez; ayrı ve kayıtlı bir işlemdir. */
export function MemberForm({
  initial,
  onSubmit,
  busy,
  error,
  onCancel,
}: {
  initial?: Member;
  onSubmit: (v: MemberFormValues) => void;
  busy?: boolean;
  error?: unknown;
  onCancel: () => void;
}) {
  const lock = useRegionLock();
  const facets = useFacets();
  const [v, setV] = useState<MemberFormValues>({
    full_name: initial?.full_name ?? "",
    phone: initial?.phone ?? "",
    province_id: initial?.province_id ?? lock.provinceId,
    district_id: initial?.district_id ?? lock.districtId,
    neighborhood: initial?.neighborhood ?? "",
    membership_status: initial?.membership_status ?? "ACTIVE",
    membership_no: initial?.membership_no ?? "",
    membership_date: initial?.membership_date ?? "",
    role_title: initial?.role_title ?? "",
    interests: initial?.interests ?? [],
    tags: initial?.tags ?? [],
    opt_in_status: false,
    consent_note: "",
  });
  const neighborhoods = useNeighborhoods(v.district_id);
  const set = (p: Partial<MemberFormValues>) => setV((s) => ({ ...s, ...p }));
  const creating = !initial;

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit(v);
      }}
      className="space-y-4"
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Ad soyad" htmlFor="m-name">
          <Input id="m-name" required value={v.full_name} onChange={(e) => set({ full_name: e.target.value })} />
        </Field>
        <Field label="Cep telefonu" htmlFor="m-phone" hint="05xx veya +90 ile yazabilirsiniz">
          <Input id="m-phone" required inputMode="tel" value={v.phone} onChange={(e) => set({ phone: e.target.value })} />
        </Field>
      </div>
      <RegionSelect
        idPrefix="m-region"
        provinceId={v.province_id}
        districtId={v.district_id}
        onChange={(p, d) => set({ province_id: p, district_id: d, neighborhood: d === v.district_id ? v.neighborhood : "" })}
        emptyLabel="Seçilmedi"
      />
      {v.district_id ? (
        <Field label="Mahalle" htmlFor="m-neighborhood">
          {neighborhoods.data?.length ? (
            <Select id="m-neighborhood" value={v.neighborhood} onChange={(e) => set({ neighborhood: e.target.value })}>
              <option value="">Seçilmedi</option>
              {neighborhoods.data.map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </Select>
          ) : (
            <Input id="m-neighborhood" value={v.neighborhood} onChange={(e) => set({ neighborhood: e.target.value })} />
          )}
        </Field>
      ) : null}
      <div className="grid gap-4 sm:grid-cols-3">
        <Field label="Üyelik durumu" htmlFor="m-status">
          <Select
            id="m-status"
            value={v.membership_status}
            onChange={(e) => set({ membership_status: e.target.value as MemberFormValues["membership_status"] })}
          >
            {Object.entries(MEMBERSHIP).map(([k, l]) => (
              <option key={k} value={k}>
                {l}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Üye numarası" htmlFor="m-no">
          <Input id="m-no" value={v.membership_no} onChange={(e) => set({ membership_no: e.target.value })} />
        </Field>
        <Field label="Üyelik tarihi" htmlFor="m-date">
          <Input id="m-date" type="date" value={v.membership_date} onChange={(e) => set({ membership_date: e.target.value })} />
        </Field>
      </div>
      <Field label="Teşkilat görevi" htmlFor="m-role">
        <Input id="m-role" list="m-role-list" value={v.role_title} onChange={(e) => set({ role_title: e.target.value })} />
        <datalist id="m-role-list">
          {facets.data?.role_titles?.map((r) => <option key={r} value={r} />)}
        </datalist>
      </Field>
      <Field label="İlgi alanları" htmlFor="m-int">
        <TagInput id="m-int" value={v.interests} onChange={(x) => set({ interests: x })} suggestions={facets.data?.interests} />
      </Field>
      <Field label="Etiketler" htmlFor="m-tags">
        <TagInput id="m-tags" value={v.tags} onChange={(x) => set({ tags: x })} suggestions={facets.data?.tags} />
      </Field>
      {creating ? (
        <div className="rounded-[10px] border border-rule bg-paper/60 p-3">
          <Checkbox
            label="Üye WhatsApp üzerinden ileti almaya açık rıza verdi"
            checked={v.opt_in_status}
            onChange={(e) => set({ opt_in_status: e.target.checked })}
          />
          {v.opt_in_status ? (
            <Field
              label="Rızanın nasıl alındığı"
              htmlFor="m-note"
              hint="Örnek: 12 Kasım il kongresinde imzalı form"
              className="mt-3"
            >
              <Textarea id="m-note" required value={v.consent_note} onChange={(e) => set({ consent_note: e.target.value })} className="min-h-14" />
            </Field>
          ) : null}
        </div>
      ) : null}
      {error ? <ErrorNote error={error} /> : null}
      <DialogFooter>
        <Button variant="ghost" onClick={onCancel}>
          Vazgeç
        </Button>
        <Button type="submit" variant="primary" disabled={busy}>
          {creating ? "Üyeyi ekle" : "Değişiklikleri kaydet"}
        </Button>
      </DialogFooter>
    </form>
  );
}

export function toCreateBody(v: MemberFormValues): Schemas["MemberCreate"] {
  return {
    full_name: v.full_name.trim(),
    phone: v.phone.trim(),
    province_id: v.province_id,
    district_id: v.district_id,
    neighborhood: v.neighborhood.trim() || null,
    membership_status: v.membership_status,
    membership_no: v.membership_no || null,
    membership_date: v.membership_date || null,
    role_title: v.role_title || null,
    interests: v.interests,
    tags: v.tags,
    language: "tr",
    opt_in_status: v.opt_in_status,
    consent_note: v.opt_in_status ? v.consent_note : null,
  };
}

export function toUpdateBody(v: MemberFormValues): Schemas["MemberUpdate"] {
  const { full_name, phone, province_id, district_id, neighborhood, membership_status, membership_no, membership_date, role_title, interests, tags, language } =
    toCreateBody(v);
  return { full_name, phone, province_id, district_id, neighborhood, membership_status, membership_no, membership_date, role_title, interests, tags, language };
}
