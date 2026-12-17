import Link from "next/link";

import { addKeyContact } from "@/app/workspace-actions";
import { Detail } from "@/components/field";
import { KeyContactForm } from "@/components/key-contact-form";
import { PageHeader } from "@/components/page-header";
import { apiGet, requireConsultant, type Client, type Engagement } from "@/lib/api";

/** Phase 235: the client's contacts, seen and added from inside the engagement. */
export default async function ContactsPage(props: PageProps<"/engagements/[id]/contacts">) {
  await requireConsultant();
  const { id } = await props.params;
  const search = await props.searchParams;
  const { engagement: e } = await apiGet<{ engagement: Engagement }>(`/engagements/${encodeURIComponent(id)}`);
  const { client } = await apiGet<{ client: Client }>(`/clients/${encodeURIComponent(e.client.id)}`);
  // Opened from "Start interview": come back to it once the contact is saved.
  const returnTo = typeof search.return_to === "string" && search.return_to.startsWith(`/engagements/${e.id}/`)
    ? search.return_to : undefined;
  const editHref = `/clients/${client.id}/edit?engagement=${encodeURIComponent(e.id)}`;
  return (
    <>
      <div className="mb-6 flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <PageHeader title="Contacts" intro={client.organization_label} />
        <Link href={editHref}
              className="inline-flex min-h-touch shrink-0 items-center justify-center rounded-peak border border-line bg-surface px-6 font-medium hover:border-brand">
          Edit contacts
        </Link>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <section className="peak-card">
          <h2 className="mb-4 text-lg font-semibold">Main contact</h2>
          <dl className="grid gap-4 sm:grid-cols-2">
            <Detail label="Name" value={client.contact_name} />
            <Detail label="Title / role" value={client.contact_title} />
            <Detail label="Email" value={client.contact_email} />
            <Detail label="Phone" value={client.contact_phone} />
          </dl>
        </section>
        <section id="add-contact" className="peak-card scroll-mt-40">
          <h2 className="mb-4 text-lg font-semibold">Add key contact</h2>
          <KeyContactForm action={addKeyContact.bind(null, client.id, e.id)} returnTo={returnTo} />
        </section>
      </div>

      <section className="peak-card mt-6">
        <h2 className="mb-4 text-lg font-semibold">Key contacts ({client.key_personnel.length})</h2>
        {client.key_personnel.length ? (
          <ul className="grid gap-3 sm:grid-cols-2">
            {client.key_personnel.map((p, i) => (
              <li key={i} className="rounded-peak border border-line p-4">
                <p className="font-medium">{p.name}</p>
                {p.role && <p className="text-sm text-ink-muted">{p.role}</p>}
                {(p.email || p.phone) && (
                  <p className="mt-1 break-words text-sm">{[p.email, p.phone].filter(Boolean).join(" · ")}</p>
                )}
              </li>
            ))}
          </ul>
        ) : <p className="text-ink-muted">No key contacts yet. Contacts added here are offered when starting an interview.</p>}
      </section>
    </>
  );
}
