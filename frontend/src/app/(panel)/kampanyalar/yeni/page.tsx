import { CampaignForm } from "@/components/campaigns/campaign-form";
import { BackLink } from "@/components/ui/back-link";
import { PageHeader } from "@/components/ui/page";

export const instant = false;
export const metadata = { title: "Yeni kampanya" };

export default function Page() {
  return (
    <>
      <PageHeader
        back={<BackLink href="/kampanyalar">Kampanyalar</BackLink>}
        title="Yeni kampanya"
        description="Taslak olarak kaydedilir. Hedef kitle ve içerik kontrolünden sonra başlatırsınız."
      />
      <CampaignForm />
    </>
  );
}
