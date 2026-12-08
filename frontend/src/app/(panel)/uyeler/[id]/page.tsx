import { MemberDetailPage } from "./view";

// Oturuma bağlı istemci görünümü; anlık gezinme doğrulaması gerekmez.
export const instant = false;
export const metadata = { title: "Üye kartı" };

export default function Page() {
  return <MemberDetailPage />;
}
