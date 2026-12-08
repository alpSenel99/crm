import { OverviewPage } from "./view";

// Oturuma bağlı istemci görünümü; anlık gezinme doğrulaması gerekmez.
export const instant = false;
export const metadata = { title: "Genel bakış" };

export default function Page() {
  return <OverviewPage />;
}
