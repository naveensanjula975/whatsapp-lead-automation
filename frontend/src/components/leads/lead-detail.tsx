"use client";

import Link from "next/link";
import { useState } from "react";

import { LeadAssignee, StatusSelect, SuggestedDetails, TagEditor, TemperatureBadge } from "@/components/leads/lead-fields";
import { Button } from "@/components/ui/button";
import { Empty, ErrorState, Loading, SimulatedBadge } from "@/components/ui/display";
import { Field, Input, Textarea } from "@/components/ui/form";
import { memberName, useBusinessProfile, useLiveDocument, useMembers, useTenant, useTenantChange, useTenantPages } from "@/lib/data";
import { dateTime, label, money, parseMoney } from "@/lib/format";
import { useBusiness } from "@/lib/session";
import type { Activity, Lead, Product } from "@/lib/types";

export function LeadDetail({ id }: { id: string }) {
  const { item: lead, error } = useLiveDocument<Lead>("leads", id);
  if (error) return <ErrorState error={error} />;
  if (lead === undefined) return <Loading />;
  if (lead === null) return <Empty title="This lead no longer exists" />;
  return <LeadFound lead={lead} />;
}

function LeadFound({ lead }: { lead: Lead }) {
  const { can } = useBusiness();
  const timezone = useBusinessProfile().data?.timezone;
  const editable = can("leads:write");
  const referral = lead.referral;
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-2">
        <TemperatureBadge lead={lead} />
        {lead.is_synthetic && <SimulatedBadge />}
        {lead.conversation_id && (
          <Button asChild size="sm" variant="outline">
            <Link href={`/app/conversations?id=${lead.conversation_id}`}>Open conversation</Link>
          </Button>
        )}
        <Button asChild size="sm" variant="outline">
          <Link href={`/app/customers?id=${lead.customer_id}`}>Open customer</Link>
        </Button>
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        <div className="space-y-1.5">
          <p className="text-sm font-medium">Status</p>
          <StatusSelect lead={lead} />
        </div>
        <div className="space-y-1.5">
          <p className="text-sm font-medium">Assigned to</p>
          <LeadAssignee lead={lead} />
        </div>
      </div>

      {editable && <DetailsForm key={`${lead.name}|${lead.email}|${lead.estimated_value_minor}`} lead={lead} />}
      <SuggestedDetails lead={lead} />

      <dl className="space-y-1.5 text-sm">
        <Fact name="Phone" value={lead.phone ?? "Not shared"} />
        <Fact name="Source" value={label(lead.source)} />
        {referral && (
          <>
            <Fact name="Advertisement" value={referral.headline ?? "Headline not supplied by Meta"} />
            {referral.body && <Fact name="Ad text" value={referral.body} />}
            <Fact name="Ad ID" value={referral.ad_id ?? "Not supplied by Meta"} />
            <Fact name="First contact" value={dateTime(referral.first_contact_at, timezone)} />
          </>
        )}
        <Fact name="Created" value={dateTime(lead.created_at, timezone)} />
        <Fact name="Last active" value={dateTime(lead.last_interaction_at, timezone)} />
      </dl>

      <InterestedProducts ids={lead.interested_products} />
      <section className="space-y-2">
        <h3 className="font-semibold">Tags</h3>
        <TagEditor lead={lead} />
      </section>
      {editable && <Appointment leadId={lead.id} timezone={timezone} />}
      <Timeline leadId={lead.id} timezone={timezone} editable={editable} />
    </div>
  );
}

function Fact({ name, value }: { name: string; value: string }) {
  return (
    <div className="grid grid-cols-[8rem_1fr] gap-2">
      <dt className="text-muted-foreground">{name}</dt>
      <dd className="break-words">{value}</dd>
    </div>
  );
}

function DetailsForm({ lead }: { lead: Lead }) {
  const [name, setName] = useState(lead.name);
  const [email, setEmail] = useState(lead.email ?? "");
  const [value, setValue] = useState(lead.estimated_value_minor === null ? "" : (lead.estimated_value_minor / 100).toFixed(2));
  const save = useTenantChange<Lead>({ success: "Lead saved" });
  const badValue = value !== "" && parseMoney(value) === null;
  return (
    <form
      className="grid gap-4 sm:grid-cols-2"
      onSubmit={(event) => {
        event.preventDefault();
        save.mutate({
          path: `/leads/${lead.id}`, method: "PATCH",
          body: { name: name.trim(), email: email.trim() || null, estimated_value_minor: value ? parseMoney(value) : null },
        });
      }}
    >
      <Field label="Name"><Input value={name} required maxLength={120} onChange={(e) => setName(e.target.value)} /></Field>
      <Field label="Email"><Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
      <Field label={`Estimated value (${lead.currency})`} error={badValue ? "Enter an amount, such as 2500" : undefined}>
        <Input inputMode="decimal" value={value} onChange={(e) => setValue(e.target.value)} />
      </Field>
      <Button type="submit" className="self-end" variant="outline" disabled={save.isPending || badValue || !name.trim()}>Save lead</Button>
    </form>
  );
}

function InterestedProducts({ ids }: { ids: string[] }) {
  if (!ids.length) return null;
  return (
    <section className="space-y-2">
      <h3 className="font-semibold">Interested in</h3>
      <ul className="list-disc pl-5 text-sm">
        {ids.map((id) => <ProductName key={id} id={id} />)}
      </ul>
    </section>
  );
}

function ProductName({ id }: { id: string }) {
  const { data, error } = useTenant<Product>(`/products/${id}`);
  if (error) return <li>Product no longer available</li>;
  return <li>{data ? `${data.name}, ${money(data.price_minor, data.currency)}` : "Loading"}</li>;
}

function Appointment({ leadId, timezone }: { leadId: string; timezone?: string }) {
  const [title, setTitle] = useState("");
  const [startsAt, setStartsAt] = useState("");
  const add = useTenantChange({
    success: "Appointment added",
    onSuccess: () => {
      setTitle("");
      setStartsAt("");
    },
  });
  const local = Intl.DateTimeFormat().resolvedOptions().timeZone;
  return (
    <section className="space-y-2">
      <h3 className="font-semibold">Add appointment</h3>
      <form
        className="grid gap-3 sm:grid-cols-2"
        onSubmit={(event) => {
          event.preventDefault();
          add.mutate({
            path: `/leads/${leadId}/appointments`, method: "POST",
            body: { title: title.trim(), starts_at: new Date(startsAt).toISOString() },
          });
        }}
      >
        <Field label="What for"><Input required maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} /></Field>
        <Field label="Starts" hint={timezone && timezone !== local ? `In your own time zone, ${local}` : undefined}>
          <Input type="datetime-local" required value={startsAt} onChange={(e) => setStartsAt(e.target.value)} />
        </Field>
        <Button type="submit" variant="outline" className="w-fit" disabled={add.isPending}>Add appointment</Button>
      </form>
    </section>
  );
}

function Timeline({ leadId, timezone, editable }: { leadId: string; timezone?: string; editable: boolean }) {
  const members = useMembers().data;
  const query = useTenantPages<Activity>(`/leads/${leadId}/activities`);
  const [note, setNote] = useState("");
  const add = useTenantChange({ success: "Note added", onSuccess: () => setNote("") });
  const actor = (uid: string) => (uid === "system" ? "System" : uid === "ai" ? "AI" : memberName(members, uid));
  return (
    <section className="space-y-3">
      <h3 className="font-semibold">Activity</h3>
      {editable && (
        <form
          className="space-y-2"
          onSubmit={(event) => {
            event.preventDefault();
            add.mutate({ path: `/leads/${leadId}/notes`, method: "POST", body: { text: note.trim() } });
          }}
        >
          <Textarea aria-label="New note" placeholder="Add a note for your team" maxLength={4000} className="min-h-16" value={note} onChange={(e) => setNote(e.target.value)} />
          <Button type="submit" size="sm" variant="outline" disabled={add.isPending || !note.trim()}>Add note</Button>
        </form>
      )}
      {query.error && <ErrorState error={query.error} onRetry={() => void query.refetch()} />}
      {query.isPending && <Loading rows={3} />}
      <ol className="space-y-3 border-l pl-4">
        {query.items.map((entry) => (
          <li key={entry.id} className="text-sm">
            <p className="break-words whitespace-pre-wrap">{entry.text}</p>
            <p className="text-xs text-muted-foreground">{actor(entry.actor)}, {dateTime(entry.created_at, timezone)}</p>
          </li>
        ))}
      </ol>
      {query.hasNextPage && (
        <Button size="sm" variant="outline" disabled={query.isFetchingNextPage} onClick={() => void query.fetchNextPage()}>Load more</Button>
      )}
    </section>
  );
}
