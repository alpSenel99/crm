"use client";

import { ImageIcon, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { authFetch, type Schemas } from "@/lib/api";

/** Görsel/video yükler; Meta örnek tutamağını (header_handle) döndürür. */
export function MediaPicker({
  format,
  handle,
  name,
  onChange,
  disabled,
}: {
  format: "IMAGE" | "VIDEO";
  handle: string;
  name?: string;
  onChange: (handle: string, name: string, mediaId: string) => void;
  disabled?: boolean;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  async function upload(file: File) {
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("for_template_example", "true");
      const res = (await (await authFetch("/api/v1/media", { method: "POST", body: fd })).json()) as Schemas["MediaUploadOut"];
      res.warnings.forEach((w) => toast.warning(w));
      if (!res.media.meta_header_handle) toast.warning("Meta örnek tutamağı alınamadı; onaya gönderirken hata verebilir.");
      onChange(res.media.meta_header_handle ?? "", res.media.original_filename, res.media.id);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Yüklenemedi");
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="flex items-center gap-3">
      <span className="grid size-10 shrink-0 place-items-center rounded-[10px] bg-rule-2 text-ink-3">
        <ImageIcon className="size-4" />
      </span>
      <span className="min-w-0 flex-1 text-[13px]">
        {handle ? (
          <span className="block truncate">{name ?? "Örnek medya yüklendi"}</span>
        ) : (
          <span className="text-ink-3">{format === "VIDEO" ? "MP4, en fazla 16 MB" : "JPEG veya PNG, en fazla 5 MB"}</span>
        )}
      </span>
      <Button size="sm" disabled={disabled || busy} onClick={() => input.current?.click()}>
        <Upload /> {busy ? "Yükleniyor" : handle ? "Değiştir" : "Örnek yükle"}
      </Button>
      <input
        ref={input}
        type="file"
        className="hidden"
        accept={format === "VIDEO" ? "video/mp4,video/3gpp" : "image/jpeg,image/png"}
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) upload(f);
          e.target.value = "";
        }}
      />
    </div>
  );
}
