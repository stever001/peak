import Link from "next/link";

import { MethodGuideContent } from "@/components/guide";
import { PageHeader } from "@/components/page-header";
import { apiGet, requireConsultant, type MethodGuide } from "@/lib/api";

/**
 * Phase 237: the Peak Engagement Guide, readable without any engagement. The wording is the one
 * approved source (`GET /method-guide`), shared with the printable guide and the engagement navigator.
 */
export default async function GuidePage() {
  await requireConsultant();
  const { guide } = await apiGet<{ guide: MethodGuide }>("/method-guide");
  return (
    <>
      <div className="mb-6 flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <PageHeader title={guide.title} />
          <p className="text-ink-muted">How a Peak engagement runs, stage by stage. Open a stage to study it.</p>
        </div>
        <Link href="/print/guide" className="peak-button shrink-0">Download / Print guide</Link>
      </div>
      <p className="peak-card">
        To see an engagement&apos;s progress and its next step, open the engagement and choose <strong>Guide</strong>.
        To practise, go to <Link href="/engagements/new?type=internal_test" className="font-medium text-brand underline">Add internal test engagement</Link>.
      </p>
      <MethodGuideContent guide={guide} />
    </>
  );
}
