import { FlowsPage } from "./view";

// Oturuma bağlı istemci görünümü; anlık gezinme doğrulaması gerekmez.
export const instant = false;
export const metadata = { title: "Karar ağaçları" };

export default function Page() {
  return <FlowsPage />;
}
