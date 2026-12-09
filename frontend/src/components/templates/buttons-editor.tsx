"use client";

import { Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/field";
import type { Btn, BtnType } from "./model";

const TYPE_LABEL: Record<BtnType, string> = {
  QUICK_REPLY: "Hızlı yanıt",
  URL: "Web bağlantısı",
  PHONE_NUMBER: "Telefonla ara",
};

export function ButtonsEditor({
  value,
  onChange,
  max = 10,
  disabled,
}: {
  value: Btn[];
  onChange: (v: Btn[]) => void;
  max?: number;
  disabled?: boolean;
}) {
  const set = (i: number, patch: Partial<Btn>) => onChange(value.map((b, j) => (j === i ? { ...b, ...patch } : b)));
  return (
    <div className="space-y-2">
      {value.map((b, i) => (
        <div key={i} className="grid gap-2 rounded-[10px] border border-rule-2 p-2 sm:grid-cols-[150px_minmax(0,1fr)_auto]">
          <Select aria-label="Buton türü" value={b.type} disabled={disabled} onChange={(e) => set(i, { type: e.target.value as BtnType })}>
            {Object.entries(TYPE_LABEL).map(([k, l]) => (
              <option key={k} value={k}>
                {l}
              </option>
            ))}
          </Select>
          <Input aria-label="Buton metni" placeholder="Buton metni (en fazla 25 karakter)" maxLength={25} value={b.text} disabled={disabled} onChange={(e) => set(i, { text: e.target.value })} />
          <Button size="icon" variant="ghost" aria-label="Butonu kaldır" disabled={disabled} onClick={() => onChange(value.filter((_, j) => j !== i))}>
            <Trash2 />
          </Button>
          {b.type === "URL" ? (
            <div className="grid gap-2 sm:col-span-3 sm:grid-cols-2">
              <Input aria-label="Adres" placeholder="https://… (değişken için {{1}})" value={b.url ?? ""} disabled={disabled} onChange={(e) => set(i, { url: e.target.value })} />
              {(b.url ?? "").includes("{{1}}") ? (
                <Input aria-label="{{1}} için örnek" placeholder="{{1}} için örnek değer" value={b.example ?? ""} disabled={disabled} onChange={(e) => set(i, { example: e.target.value })} />
              ) : null}
            </div>
          ) : null}
          {b.type === "PHONE_NUMBER" ? (
            <Input className="sm:col-span-3" aria-label="Telefon" placeholder="+90…" value={b.phone_number ?? ""} disabled={disabled} onChange={(e) => set(i, { phone_number: e.target.value })} />
          ) : null}
        </div>
      ))}
      {value.length < max ? (
        <Button size="sm" variant="ghost" disabled={disabled} onClick={() => onChange([...value, { type: "QUICK_REPLY", text: "" }])}>
          <Plus /> Buton ekle
        </Button>
      ) : null}
    </div>
  );
}
