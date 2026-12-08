import { SegmentsPage } from "./view";

// Oturuma bağlı istemci görünümü; anlık gezinme doğrulaması gerekmez.
export const instant = false;
export const metadata = { title: "Segmentler" };

export default function Page() {
  return <SegmentsPage />;
}
