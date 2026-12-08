"use client";

import { Field, Select } from "@/components/ui/field";
import { useDistricts, useProvinces, useRegionLock } from "@/lib/hooks";

/** İl ve ilçe seçimi. Kullanıcının yetki bölgesi sabitse ilgili seçici kilitlenir. */
export function RegionSelect({
  provinceId,
  districtId,
  onChange,
  allowEmpty = true,
  emptyLabel = "Tümü",
  idPrefix = "region",
}: {
  provinceId: number | null;
  districtId: number | null;
  onChange: (p: number | null, d: number | null) => void;
  allowEmpty?: boolean;
  emptyLabel?: string;
  idPrefix?: string;
}) {
  const lock = useRegionLock();
  const provinces = useProvinces();
  const effProvince = lock.provinceId ?? provinceId;
  const districts = useDistricts(effProvince);
  return (
    <div className="grid grid-cols-2 gap-3">
      <Field label="İl" htmlFor={`${idPrefix}-p`}>
        <Select
          id={`${idPrefix}-p`}
          value={effProvince ?? ""}
          disabled={!!lock.provinceId}
          onChange={(e) => onChange(e.target.value ? Number(e.target.value) : null, null)}
        >
          {allowEmpty || !effProvince ? <option value="">{emptyLabel}</option> : null}
          {provinces.data?.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </Select>
      </Field>
      <Field label="İlçe" htmlFor={`${idPrefix}-d`}>
        <Select
          id={`${idPrefix}-d`}
          value={lock.districtId ?? districtId ?? ""}
          disabled={!!lock.districtId || !effProvince}
          onChange={(e) => onChange(effProvince, e.target.value ? Number(e.target.value) : null)}
        >
          <option value="">{effProvince ? emptyLabel : "Önce il seçin"}</option>
          {districts.data?.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
            </option>
          ))}
        </Select>
      </Field>
    </div>
  );
}
