import { updateClient } from "@/app/workspace-actions";
import { ClientForm } from "@/components/client-form";
import { EngagementNav } from "@/components/engagement-nav";
import { PageHeader } from "@/components/page-header";
import { apiGet, requireConsultant, type Client, type Engagement } from "@/lib/api";

export default async function EditClientPage(props: PageProps<"/clients/[id]/edit">) {
  await requireConsultant();
  const { id } = await props.params;
  const search = await props.searchParams;
  const { client } = await apiGet<{ client: Client }>(`/clients/${encodeURIComponent(id)}`);
  // Phase 235: opened from an engagement's Contacts, it keeps that engagement's context and returns there.
  const engagementId = typeof search.engagement === "string" && search.engagement ? search.engagement : null;
  const engagement = engagementId
    ? (await apiGet<{ engagement: Engagement }>(`/engagements/${encodeURIComponent(engagementId)}`)).engagement
    : null;
  const from = engagement && engagement.client.id === client.id ? engagement : null;
  const back = from ? `/engagements/${from.id}/contacts` : `/clients/${client.id}`;
  return (
    <>
      {from && <EngagementNav engagementId={from.id} active="contacts" />}
      <PageHeader title={`Edit ${client.organization_label}`} />
      <ClientForm action={updateClient.bind(null, client.id)} client={client}
                  cancelHref={back} returnTo={from ? back : undefined} submitLabel="Save changes" />
    </>
  );
}
