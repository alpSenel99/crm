import { MembersPage } from "./view";

// Oturuma bağlı istemci görünümü; anlık gezinme doğrulaması gerekmez.
export const instant = false;
export const metadata = { title: "Üyeler" };

export default function Page() {
  return <MembersPage />;
}
