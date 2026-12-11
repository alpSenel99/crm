"use client";

import { useQuery } from "@tanstack/react-query";
import { Checkbox, Field, Input, Select } from "@/components/ui/field";
import { api, type Schemas, unwrap } from "@/lib/api";
import { useFacets, useNeighborhoods } from "@/lib/hooks";
import { MEMBERSHIP } from "@/lib/labels";
import { fmtDate } from "@/lib/utils";
import { RegionSelect } from "./region-select";
import { TagInput } from "./tag-input";

export type MemberFilter = Schemas["MemberFilter"];

const ATTENDANCE: Record<string, string> = { GOING: "Katılacak", NOT_GOING: "Katılmayacak", ATTENDED: "Katıldı" };

/** Üye listesi, segment ve kampanya hedef kitlesinde ortak kullanılan filtre formu. */
export function MemberFilterForm({
  value,
  onChange,
  showSearch = true,
  compact = false,
}: {
  value: MemberFilter;
  onChange: (v: MemberFilter) => void;
  showSearch?: boolean;
  compact?: boolean;
}) {
  const facets = useFacets();
  const neighborhoods = useNeighborhoods(value.district_ids?.[0]);
  const events = useQuery({
    queryKey: ["events"],
    queryFn: () => unwrap(api.GET("/api/v1/events", { params: { query: { upcoming: false } } })),
    staleTime: 60_000,
  });
  const set = (patch: Partial<MemberFilter>) => onChange({ ...value, ...patch });
  const statuses = value.membership_statuses ?? [];

  return (
    <div className={compact ? "space-y-3" : "space-y-4"}>
      {showSearch ? (
        <Field label="Ad veya telefon" htmlFor="f-q">
          <Input id="f-q" value={value.q ?? ""} onChange={(e) => set({ q: e.target.value || null })} placeholder="Ara" />
        </Field>
      ) : null}
      <RegionSelect
        idPrefix="f-region"
        provinceId={value.province_ids?.[0] ?? null}
        districtId={value.district_ids?.[0] ?? null}
        onChange={(p, d) => set({ province_ids: p ? [p] : [], district_ids: d ? [d] : [], neighborhoods_any: [] })}
      />
      {neighborhoods.data?.length ? (
        <Field label="Mahalle" htmlFor="f-nb">
          <TagInput id="f-nb" value={value.neighborhoods_any ?? []} onChange={(v) => set({ neighborhoods_any: v })} suggestions={neighborhoods.data} placeholder="Mahalle seçin" />
        </Field>
      ) : null}
      <Field label="WhatsApp rızası" htmlFor="f-optin">
        <Select
          id="f-optin"
          value={value.opt_in == null ? "" : String(value.opt_in)}
          onChange={(e) => set({ opt_in: e.target.value === "" ? null : e.target.value === "true" })}
        >
          <option value="">Fark etmez</option>
          <option value="true">Rıza veren</option>
          <option value="false">Rıza vermeyen</option>
        </Select>
      </Field>
      <fieldset>
        <legend className="mb-1.5 text-[13px] font-medium text-ink-2">Üyelik durumu</legend>
        <div className="flex flex-wrap gap-x-4 gap-y-1.5">
          {Object.entries(MEMBERSHIP).map(([k, label]) => (
            <Checkbox
              key={k}
              label={label}
              checked={statuses.includes(k as never)}
              onChange={(e) =>
                set({
                  membership_statuses: (e.target.checked
                    ? [...statuses, k]
                    : statuses.filter((s) => s !== k)) as MemberFilter["membership_statuses"],
                })
              }
            />
          ))}
        </div>
      </fieldset>
      <Field label="Bu etiketlerden en az biri" htmlFor="f-tags-any">
        <TagInput
          id="f-tags-any"
          value={value.tags_any ?? []}
          onChange={(v) => set({ tags_any: v })}
          suggestions={facets.data?.tags}
          placeholder="Etiket seçin"
        />
      </Field>
      <Field label="Bu etiketlerin hepsi" htmlFor="f-tags-all">
        <TagInput id="f-tags-all" value={value.tags_all ?? []} onChange={(v) => set({ tags_all: v })} suggestions={facets.data?.tags} placeholder="Etiket seçin" />
      </Field>
      <Field label="Bu etiketler olmasın" htmlFor="f-tags-none">
        <TagInput id="f-tags-none" value={value.tags_none ?? []} onChange={(v) => set({ tags_none: v })} suggestions={facets.data?.tags} placeholder="Etiket seçin" />
      </Field>
      <Field label="İlgi alanı" htmlFor="f-int">
        <TagInput id="f-int" value={value.interests_any ?? []} onChange={(v) => set({ interests_any: v })} suggestions={facets.data?.interests} placeholder="İlgi alanı seçin" />
      </Field>
      <Field label="Teşkilat görevi" htmlFor="f-role">
        <TagInput id="f-role" value={value.role_titles ?? []} onChange={(v) => set({ role_titles: v })} suggestions={facets.data?.role_titles} placeholder="Görev seçin" />
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Üyelik tarihi, başlangıç" htmlFor="f-from">
          <Input id="f-from" type="date" value={value.membership_date_from ?? ""} onChange={(e) => set({ membership_date_from: e.target.value || null })} />
        </Field>
        <Field label="bitiş" htmlFor="f-to">
          <Input id="f-to" type="date" value={value.membership_date_to ?? ""} onChange={(e) => set({ membership_date_to: e.target.value || null })} />
        </Field>
      </div>
      {events.data?.length ? (
        <div className="grid grid-cols-[minmax(0,3fr)_minmax(0,2fr)] gap-3">
          <Field label="Etkinlik" htmlFor="f-ev">
            <Select
              id="f-ev"
              value={value.attended_event_ids?.[0] ?? ""}
              onChange={(e) => set({ attended_event_ids: e.target.value ? [e.target.value] : [] })}
            >
              <option value="">Seçilmedi</option>
              {events.data.map((ev) => (
                <option key={ev.id} value={ev.id}>
                  {ev.name} ({fmtDate(ev.starts_at)})
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Katılım" htmlFor="f-att">
            <Select
              id="f-att"
              value={value.attendance_statuses?.[0] ?? ""}
              disabled={!value.attended_event_ids?.length}
              onChange={(e) =>
                set({ attendance_statuses: (e.target.value ? [e.target.value] : []) as MemberFilter["attendance_statuses"] })
              }
            >
              <option value="">Herhangi</option>
              {Object.entries(ATTENDANCE).map(([k, l]) => (
                <option key={k} value={k}>
                  {l}
                </option>
              ))}
            </Select>
          </Field>
        </div>
      ) : null}
    </div>
  );
}

/** Filtre nesnesindeki boş alanları atar (istek ve kayıt için). */
export function cleanFilter(f: MemberFilter): MemberFilter {
  const out: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(f)) {
    if (v == null || v === "" || (Array.isArray(v) && v.length === 0)) continue;
    out[k] = v;
  }
  return out as MemberFilter;
}

export function activeFilterCount(f: MemberFilter) {
  return Object.keys(cleanFilter({ ...f, q: null })).length;
}
