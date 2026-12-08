/** Filtre nesnesini FastAPI'nin beklediği biçimde (dizi = tekrarlanan anahtar) sorgu dizesine çevirir. */
export function toQuery(obj: Record<string, unknown>) {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(obj)) {
    if (v == null || v === "") continue;
    if (Array.isArray(v)) v.forEach((x) => sp.append(k, String(x)));
    else sp.set(k, String(v));
  }
  return sp.toString();
}
