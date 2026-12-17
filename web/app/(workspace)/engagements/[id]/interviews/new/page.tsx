import { startInterview } from "@/app/discovery-actions";
import { InterviewStartForm } from "@/components/interview-start-form";
import { PageHeader } from "@/components/page-header";
import { apiGet, requireConsultant, type Discovery, type Engagement } from "@/lib/api";

export default async function NewInterviewPage(props: PageProps<"/engagements/[id]/interviews/new">) {
  await requireConsultant();
  const { id } = await props.params;
  const [{ engagement }, { discovery }] = await Promise.all([
    apiGet<{ engagement: Engagement }>(`/engagements/${encodeURIComponent(id)}`),
    apiGet<{ discovery: Discovery }>(`/engagements/${encodeURIComponent(id)}/discovery`),
  ]);
  const here = `/engagements/${engagement.id}/interviews/new`;
  return (
    <>
      <PageHeader title="Start interview" />
      <InterviewStartForm action={startInterview.bind(null, engagement.id)}
                          keyPersonnel={discovery.key_personnel}
                          addContactHref={`/engagements/${engagement.id}/contacts?return_to=${encodeURIComponent(here)}#add-contact`}
                          cancelHref={`/engagements/${engagement.id}/interviews`} />
    </>
  );
}
