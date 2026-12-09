"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { Field, Input, Textarea } from "@/components/ui/field";
import { ErrorNote } from "@/components/ui/page";
import { api, unwrap } from "@/lib/api";

/** KVKK m.11 bilgi edinme: üyenin tüm verisini JSON olarak indirir (denetim kaydına yazılır). */
export async function downloadKvkkExport(memberId: string, name: string) {
  const data = await unwrap(api.GET("/api/v1/members/{member_id}/kvkk-export", { params: { path: { member_id: memberId } } }));
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `kvkk-${name.toLocaleLowerCase("tr").replace(/[^a-z0-9ğüşıöç]+/g, "-")}.json`;
  a.click();
  URL.revokeObjectURL(url);
}

/** Unutulma hakkı: geri alınamaz. Ad yazılarak onaylanır, gerekçe zorunludur. */
export function AnonymizeDialog({
  memberId,
  name,
  open,
  onOpenChange,
  onDone,
}: {
  memberId: string;
  name: string;
  open: boolean;
  onOpenChange: (v: boolean) => void;
  onDone?: () => void;
}) {
  const qc = useQueryClient();
  const [reason, setReason] = useState("");
  const [typed, setTyped] = useState("");
  const m = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/members/{member_id}/anonymize", {
          params: { path: { member_id: memberId } },
          body: { confirm: true, reason },
        }),
      ),
    onSuccess: () => {
      toast.success("Üye anonimleştirildi");
      qc.invalidateQueries({ queryKey: ["members"] });
      qc.invalidateQueries({ queryKey: ["member", memberId] });
      onOpenChange(false);
      onDone?.();
    },
  });
  const matches = typed.trim().toLocaleLowerCase("tr") === name.trim().toLocaleLowerCase("tr");
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        title="Üyeyi anonimleştir"
        description="Ad, telefon, notlar ve mesaj içerikleri kalıcı olarak silinir. Bu işlem geri alınamaz."
      >
        <div className="space-y-4">
          <div className="rounded-[10px] border border-error/30 bg-error-wash px-3 py-2 text-sm text-error">
            İstatistikler için yalnızca kimliği belirsiz sayımlar kalır. Denetim kaydında işlemi kimin, ne zaman ve hangi
            gerekçeyle yaptığı tutulur.
          </div>
          <Field label="Gerekçe" htmlFor="an-reason" hint="Örnek: 3 Aralık tarihli KVKK silme başvurusu">
            <Textarea id="an-reason" value={reason} onChange={(e) => setReason(e.target.value)} className="min-h-16" />
          </Field>
          <Field label={`Onaylamak için üyenin adını yazın: ${name}`} htmlFor="an-name">
            <Input id="an-name" value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" />
          </Field>
          {m.error ? <ErrorNote error={m.error} /> : null}
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Vazgeç
          </Button>
          <Button variant="danger" disabled={!matches || reason.trim().length < 3 || m.isPending} onClick={() => m.mutate()}>
            Kalıcı olarak anonimleştir
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
