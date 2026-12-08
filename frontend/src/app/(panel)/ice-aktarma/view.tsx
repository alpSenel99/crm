"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, FileSpreadsheet, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { toast } from "sonner";
import { RegionSelect } from "@/components/members/region-select";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field, Select } from "@/components/ui/field";
import { Empty, ErrorNote, PageHeader, Section, Spinner } from "@/components/ui/page";
import { Table, Td, Th, Tr } from "@/components/ui/table";
import { api, authFetch, download, type Schemas, unwrap } from "@/lib/api";
import { cn, fmtDateTime, fmtNum } from "@/lib/utils";

type Job = Schemas["ImportJobOut"];
type ErrorRow = { row: number; type: string; error: string };

const ROW_KIND: Record<string, { label: string; tone: "error" | "warn" | "neutral" }> = {
  invalid: { label: "Geçersiz", tone: "error" },
  duplicate_in_file: { label: "Dosyada tekrar", tone: "warn" },
  duplicate_existing: { label: "Zaten kayıtlı", tone: "neutral" },
  deleted: { label: "Silinmiş üye", tone: "warn" },
  warning: { label: "Uyarı", tone: "neutral" },
};

export function ImportPage() {
  const qc = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [onDuplicate, setOnDuplicate] = useState<"skip" | "update">("skip");
  const [region, setRegion] = useState<{ p: number | null; d: number | null }>({ p: null, d: null });
  const [result, setResult] = useState<Job | null>(null);

  const jobs = useQuery({
    queryKey: ["import-jobs"],
    queryFn: () => unwrap(api.GET("/api/v1/import-jobs", { params: { query: { limit: 20 } } })),
  });

  const run = useMutation({
    mutationFn: async () => {
      const fd = new FormData();
      fd.append("file", file as File);
      fd.append("on_duplicate", onDuplicate);
      if (region.p) fd.append("default_province_id", String(region.p));
      if (region.d) fd.append("default_district_id", String(region.d));
      const res = await authFetch("/api/v1/members/import", { method: "POST", body: fd });
      return (await res.json()) as Job;
    },
    onSuccess: (job) => {
      setResult(job);
      setFile(null);
      qc.invalidateQueries({ queryKey: ["import-jobs"] });
      qc.invalidateQueries({ queryKey: ["members"] });
      toast.success(`${fmtNum(job.inserted)} üye eklendi, ${fmtNum(job.updated)} üye güncellendi`);
    },
  });

  const pick = (f: File | undefined) => {
    if (!f) return;
    if (!/\.(csv|xlsx)$/i.test(f.name)) {
      toast.error("Yalnızca .csv veya .xlsx dosyası yükleyebilirsiniz.");
      return;
    }
    setFile(f);
    setResult(null);
  };

  return (
    <>
      <PageHeader
        title="İçe aktarma"
        description="Üye listesini CSV veya Excel dosyasından aktarın. Telefon numarası aynı olan kayıtlar tekrar eklenmez."
        actions={
          <Button size="sm" onClick={() => download("/api/v1/members/import-template", "uye-sablonu.csv").catch((e) => toast.error(e.message))}>
            <Download /> Örnek dosyayı indir
          </Button>
        }
      />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
        <Section title="Dosya yükle">
          <button
            type="button"
            onClick={() => input.current?.click()}
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragging(false);
              pick(e.dataTransfer.files[0]);
            }}
            className={cn(
              "flex w-full flex-col items-center justify-center gap-2 rounded-[10px] border-2 border-dashed px-6 py-10 text-center transition-colors",
              dragging ? "border-compass bg-compass-wash" : "border-rule hover:border-ink-3",
            )}
          >
            {file ? (
              <>
                <FileSpreadsheet className="size-7 text-compass" />
                <span className="font-medium">{file.name}</span>
                <span className="text-[13px] text-ink-3">{fmtNum(Math.ceil(file.size / 1024))} KB. Değiştirmek için tıklayın.</span>
              </>
            ) : (
              <>
                <Upload className="size-7 text-ink-3" />
                <span className="font-medium">Dosyayı buraya sürükleyin ya da seçmek için tıklayın</span>
                <span className="text-[13px] text-ink-3">.csv (UTF-8 veya Windows-1254) ya da .xlsx</span>
              </>
            )}
          </button>
          <input ref={input} type="file" accept=".csv,.xlsx" className="hidden" onChange={(e) => pick(e.target.files?.[0])} />

          <div className="mt-5 grid gap-4 sm:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
            <Field label="Telefonu zaten kayıtlı olan satırlar" htmlFor="imp-dup">
              <Select id="imp-dup" value={onDuplicate} onChange={(e) => setOnDuplicate(e.target.value as "skip" | "update")}>
                <option value="skip">Atla, mevcut kaydı koru</option>
                <option value="update">Mevcut kaydı güncelle</option>
              </Select>
            </Field>
            <div>
              <RegionSelect
                idPrefix="imp"
                provinceId={region.p}
                districtId={region.d}
                onChange={(p, d) => setRegion({ p, d })}
                emptyLabel="Dosyadaki gibi"
              />
              <p className="mt-1.5 text-[13px] text-ink-3">İl veya ilçe sütunu boş olan satırlara uygulanır.</p>
            </div>
          </div>
          {run.error ? <ErrorNote error={run.error} className="mt-4" /> : null}
          <div className="mt-5 flex justify-end">
            <Button variant="primary" disabled={!file || run.isPending} onClick={() => run.mutate()}>
              {run.isPending ? "Aktarılıyor" : "Aktarmayı başlat"}
            </Button>
          </div>
          {result ? <ResultSummary job={result} /> : null}
        </Section>

        <aside className="space-y-3 text-sm leading-relaxed text-ink-2">
          <h2 className="font-cond text-[17px] font-semibold text-ink">Rıza kuralları</h2>
          <p>
            &quot;Açık rıza&quot; sütunu <strong className="font-medium text-ink">evet</strong> olan satırlar rıza vermiş sayılır ve
            kaynak olarak dosya adı kaydedilir.
          </p>
          <p>Daha önce rızasını geri çekmiş bir üyenin rızası dosyayla yeniden açılmaz.</p>
          <p>İçe aktarma hiçbir üyenin mevcut rızasını kaldırmaz; geri çekme yalnızca üye kartından yapılır.</p>
          <p>Silinmiş üyelerle eşleşen satırlar atlanır ve hata listesinde gösterilir.</p>
        </aside>
      </div>

      <h2 className="mt-8 mb-2 font-cond text-[17px] font-semibold">Geçmiş aktarımlar</h2>
      {jobs.isPending ? (
        <Spinner />
      ) : jobs.error ? (
        <ErrorNote error={jobs.error} />
      ) : jobs.data.items.length === 0 ? (
        <Empty title="Henüz içe aktarma yapılmadı" />
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Dosya</Th>
              <Th>Tarih</Th>
              <Th className="text-right">Satır</Th>
              <Th className="text-right">Eklenen</Th>
              <Th className="text-right">Güncellenen</Th>
              <Th className="text-right">Tekrar</Th>
              <Th className="text-right">Hatalı</Th>
              <Th />
            </tr>
          </thead>
          <tbody>
            {jobs.data.items.map((j) => (
              <Tr key={j.id}>
                <Td className="font-medium">{j.filename}</Td>
                <Td className="whitespace-nowrap">{fmtDateTime(j.created_at)}</Td>
                <Td className="text-right">{fmtNum(j.total_rows)}</Td>
                <Td className="text-right">{fmtNum(j.inserted)}</Td>
                <Td className="text-right">{fmtNum(j.updated)}</Td>
                <Td className="text-right">{fmtNum(j.duplicates)}</Td>
                <Td className={cn("text-right", j.failed > 0 && "text-error")}>{fmtNum(j.failed)}</Td>
                <Td className="text-right">
                  {j.error_rows.length ? <ErrorsButton job={j} /> : null}
                </Td>
              </Tr>
            ))}
          </tbody>
        </Table>
      )}
    </>
  );
}

function ErrorsButton({ job }: { job: Job }) {
  return (
    <Button
      size="sm"
      variant="ghost"
      onClick={() => download(`/api/v1/import-jobs/${job.id}/errors.csv`, "hatali-satirlar.csv").catch((e) => toast.error(e.message))}
    >
      <Download /> Hatalı satırlar
    </Button>
  );
}

function ResultSummary({ job }: { job: Job }) {
  const rows = job.error_rows as unknown as ErrorRow[];
  return (
    <div className="mt-6 border-t border-rule-2 pt-5">
      <p className="text-sm">
        <strong className="font-medium">{job.filename}</strong>: {fmtNum(job.total_rows)} satır okundu,{" "}
        {fmtNum(job.inserted)} eklendi, {fmtNum(job.updated)} güncellendi, {fmtNum(job.duplicates)} tekrar,{" "}
        <span className={job.failed ? "text-error" : ""}>{fmtNum(job.failed)} hatalı</span>.
      </p>
      {rows.length ? (
        <>
          <div className="mt-3 max-h-72 overflow-y-auto rounded-[6px] border border-rule">
            <table className="w-full text-[13px]">
              <thead className="sticky top-0 bg-paper">
                <tr className="text-left text-ink-2">
                  <th className="px-3 py-1.5 font-medium">Satır</th>
                  <th className="px-3 py-1.5 font-medium">Tür</th>
                  <th className="px-3 py-1.5 font-medium">Açıklama</th>
                </tr>
              </thead>
              <tbody>
                {rows.slice(0, 200).map((r, i) => {
                  const k = ROW_KIND[r.type] ?? { label: r.type, tone: "neutral" as const };
                  return (
                    <tr key={i} className="border-t border-rule-2">
                      <td className="px-3 py-1.5">{r.row}</td>
                      <td className="px-3 py-1.5">
                        <Badge tone={k.tone}>{k.label}</Badge>
                      </td>
                      <td className="px-3 py-1.5">{r.error}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <div className="mt-2">
            <ErrorsButton job={job} />
          </div>
        </>
      ) : null}
    </div>
  );
}
