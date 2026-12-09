"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { toast } from "sonner";
import { draftVars, fromTemplate } from "@/components/templates/model";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { Field, Input, Select } from "@/components/ui/field";
import { ErrorNote } from "@/components/ui/page";
import { api, unwrap } from "@/lib/api";

const STATIC = new Set(["static", "campaign.static", "event.name", "event.date", "event.time", "event.location"]);

/** 24 saatlik pencere kapalıyken tek üyeye onaylı şablonla yazma. Medya isteyen şablonlar listelenmez. */
export function TemplateSendDialog({
  memberId,
  open,
  onOpenChange,
  onSent,
}: {
  memberId: string;
  open: boolean;
  onOpenChange: (v: boolean) => void;
  onSent: () => void;
}) {
  const [templateId, setTemplateId] = useState("");
  const [values, setValues] = useState<Record<string, string>>({});
  const templates = useQuery({
    queryKey: ["templates", "APPROVED"],
    queryFn: () => unwrap(api.GET("/api/v1/templates", { params: { query: { status: "APPROVED" } } })),
    enabled: open,
  });
  const usable = (templates.data ?? []).filter((t) => t.kind === "TEXT");
  const draft = useMemo(() => {
    const t = usable.find((x) => x.id === templateId);
    return t ? fromTemplate(t as Parameters<typeof fromTemplate>[0]) : null;
  }, [usable, templateId]);
  const needs = draft ? draftVars(draft).filter((v) => STATIC.has(draft.mapping[v] ?? "")) : [];
  const urlButtons = draft?.buttons.map((b, i) => ({ b, i })).filter(({ b }) => b.type === "URL" && (b.url ?? "").includes("{{1}}")) ?? [];
  const [buttonParams, setButtonParams] = useState<Record<string, string>>({});
  const send = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/messages/template", {
          body: { member_id: memberId, template_id: templateId, values, button_params: buttonParams },
        }),
      ),
    onSuccess: () => {
      toast.success("Şablon mesajı gönderildi");
      onOpenChange(false);
      setTemplateId("");
      setValues({});
      onSent();
    },
  });
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent title="Şablonla yaz" description="Üye son 24 saatte yazmadığı için yalnızca Meta onaylı bir şablonla mesaj başlatabilirsiniz.">
        <div className="space-y-4">
          <Field label="Onaylı metin şablonu" htmlFor="ts-tpl">
            <Select id="ts-tpl" value={templateId} onChange={(e) => setTemplateId(e.target.value)}>
              <option value="">Şablon seçin</option>
              {usable.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
            </Select>
          </Field>
          {draft ? <p className="rounded-[10px] bg-paper px-3 py-2 text-[13px] whitespace-pre-wrap text-ink-2">{draft.body}</p> : null}
          {needs.map((v) => (
            <Field key={v} label={`{{${v}}}`} htmlFor={`ts-${v}`}>
              <Input id={`ts-${v}`} value={values[v] ?? ""} onChange={(e) => setValues({ ...values, [v]: e.target.value })} />
            </Field>
          ))}
          {urlButtons.map(({ b, i }) => (
            <Field key={i} label={`"${b.text}" bağlantısındaki {{1}}`} htmlFor={`ts-b-${i}`}>
              <Input id={`ts-b-${i}`} value={buttonParams[String(i)] ?? ""} onChange={(e) => setButtonParams({ ...buttonParams, [String(i)]: e.target.value })} />
            </Field>
          ))}
          {send.error ? <ErrorNote error={send.error} /> : null}
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Vazgeç
          </Button>
          <Button variant="primary" disabled={!templateId || send.isPending} onClick={() => send.mutate()}>
            Şablonu gönder
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
