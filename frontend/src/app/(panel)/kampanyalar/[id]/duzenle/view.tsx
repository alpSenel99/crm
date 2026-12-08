"use client";

import { useQuery } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { CampaignForm } from "@/components/campaigns/campaign-form";
import { BackLink } from "@/components/ui/back-link";
import { ErrorNote, PageHeader, Spinner } from "@/components/ui/page";
import { api, unwrap } from "@/lib/api";

export function EditCampaignPage() {
  const { id } = useParams<{ id: string }>();
  const q = useQuery({
    queryKey: ["campaign", id],
    queryFn: () => unwrap(api.GET("/api/v1/campaigns/{campaign_id}", { params: { path: { campaign_id: id } } })),
  });
  return (
    <>
      <PageHeader back={<BackLink href={`/kampanyalar/${id}`}>Kampanya</BackLink>} title="Taslağı düzenle" />
      {q.isPending ? (
        <Spinner />
      ) : q.error ? (
        <ErrorNote error={q.error} />
      ) : q.data.status !== "DRAFT" ? (
        <ErrorNote error={new Error("Yalnızca taslak kampanyalar düzenlenebilir.")} />
      ) : (
        <CampaignForm campaign={q.data} />
      )}
    </>
  );
}
