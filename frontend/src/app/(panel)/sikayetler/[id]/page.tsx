import { ComplaintDetailPage } from "./view";

// Oturuma bağlı istemci görünümü; anlık gezinme doğrulaması gerekmez.
export const instant = false;
export const metadata = { title: "Şikâyet" };

export default function Page() {
  return <ComplaintDetailPage />;
}
