import { ImportPage } from "./view";

// Oturuma bağlı istemci görünümü; anlık gezinme doğrulaması gerekmez.
export const instant = false;
export const metadata = { title: "İçe aktarma" };

export default function Page() {
  return <ImportPage />;
}
