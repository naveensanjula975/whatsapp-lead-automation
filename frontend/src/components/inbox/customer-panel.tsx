"use client";

import Link from "next/link";
import { useState, type ReactNode } from "react";

import { AssigneeSelect, StatusSelect, SuggestedDetails, TagEditor, TemperatureBadge } from "@/components/leads/lead-fields";
import { Button } from "@/components/ui/button";
import { Await, ErrorState, Loading } from "@/components/ui/display";
import { Textarea } from "@/components/ui/form";
import { memberName, useBusinessProfile, useLive, useLiveDocument, useMembers, useTenant, useTenantChange } from "@/lib/data";
import { dateTime, label, money } from "@/lib/format";
import { useBusiness } from "@/lib/session";
import type { Conversation, Customer, InternalNote, Lead } from "@/lib/types";

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="space-y-2 border-t py-4 first:border-t-0 first:pt-0">
      <h3 className="text-sm font-semibold">{title}</h3>
      {children}
    </section>
  );
}

const CONSENT: Record<Customer["consent"], string> = {
  unknown: "No consent recorded",
  inbound: "Wrote to you first. You can reply, but not send marketing.",
  opted_in: "Opted in to messages",
  opted_out: "Opted out. Nothing can be sent.",
};

export function CustomerPanel({ conversation }: { conversation: Conversation }) {
  const { can } = useBusiness();
  const timezone = useBusinessProfile().data?.timezone;
  const customer = useTenant<Customer>(`/customers/${conversation.customer_id}`);
  const assign = useTenantChange({ success: "Conversation assigned" });
  const canReply = can("conversations:reply");

  return (
    <div>
      <Section title="Customer">
        <Await query={customer} rows={2}>
          {(data) => (
            <dl className="space-y-1 text-sm">
              <Fact name="Phone">{data.phone ?? "Not shared"}</Fact>
              <Fact name="Email">{data.email ?? "Not given"}</Fact>
              <Fact name="Language">{data.language ? label(data.language) : "Not known yet"}</Fact>
              <Fact name="Consent">{CONSENT[data.consent]}</Fact>
              <Fact name="First contact">{dateTime(data.created_at, timezone)}</Fact>
            </dl>
          )}
        </Await>
        <div className="flex flex-wrap gap-2 pt-1">
          <Button asChild size="sm" variant="outline">
            <Link href={`/app/customers?id=${conversation.customer_id}`}>Open customer</Link>
          </Button>
          {can("orders:write") && (
            <Button asChild size="sm" variant="outline">
              <Link href={`/app/orders?customer=${conversation.customer_id}`}>Create order</Link>
            </Button>
          )}
        </div>
      </Section>

      <Section title="Assigned to">
        <AssigneeSelect
          label="Assign conversation to" value={conversation.assigned_to} disabled={!canReply || assign.isPending}
          onChange={(uid) =>
            assign.mutate({ path: `/conversations/${conversation.id}`, method: "PATCH", body: { assigned_to: uid } })
          }
        />
      </Section>

      {conversation.lead_id && <LeadSection leadId={conversation.lead_id} />}
      <SummarySection conversation={conversation} canReply={canReply} />
      <FollowupSection conversation={conversation} canReply={canReply} timezone={timezone} />
      <NotesSection conversation={conversation} canReply={canReply} timezone={timezone} />
    </div>
  );
}

function Fact({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[7rem_1fr] gap-2">
      <dt className="text-muted-foreground">{name}</dt>
      <dd className="min-w-0 break-words">{children}</dd>
    </div>
  );
}

function LeadSection({ leadId }: { leadId: string }) {
  const { item: lead, error } = useLiveDocument<Lead>("leads", leadId);
  if (error) return <Section title="Lead"><ErrorState error={error} /></Section>;
  if (lead === undefined) return <Section title="Lead"><Loading rows={2} /></Section>;
  if (lead === null) return null;
  return (
    <Section title="Lead">
      <div className="flex items-center gap-2">
        <TemperatureBadge lead={lead} />
        <Link href={`/app/leads?id=${lead.id}`} className="text-sm text-primary underline underline-offset-4">Open lead</Link>
      </div>
      <dl className="space-y-1 text-sm">
        <Fact name="Source">{label(lead.source)}</Fact>
        {lead.referral?.headline && <Fact name="Advertisement">{lead.referral.headline}</Fact>}
        {lead.estimated_value_minor !== null && <Fact name="Est. value">{money(lead.estimated_value_minor, lead.currency)}</Fact>}
      </dl>
      <StatusSelect lead={lead} />
      <TagEditor lead={lead} />
      <SuggestedDetails lead={lead} />
    </Section>
  );
}

function SummarySection({ conversation, canReply }: { conversation: Conversation; canReply: boolean }) {
  const summarise = useTenantChange();
  if (!canReply && !conversation.summary) return null;
  return (
    <Section title="Summary">
      <p className="text-sm">{conversation.summary ?? <span className="text-muted-foreground">Not written yet.</span>}</p>
      {canReply && (
        <Button
          size="sm" variant="outline" disabled={summarise.isPending}
          onClick={() => summarise.mutate({ path: `/conversations/${conversation.id}/summary`, method: "POST" })}
        >
          {summarise.isPending ? "Summarising" : conversation.summary ? "Summarise again" : "Summarise with AI"}
        </Button>
      )}
    </Section>
  );
}

interface Followup {
  id: string;
  run_at: string;
  text: string | null;
  only_interested: boolean;
}

interface PartProps {
  conversation: Conversation;
  canReply: boolean;
  timezone?: string;
}

function FollowupSection({ conversation, canReply, timezone }: PartProps) {
  const query = useTenant<Followup[]>(`/conversations/${conversation.id}/followups`);
  const cancel = useTenantChange({ success: "Follow-ups cancelled" });
  if (!query.data?.length) return null;
  return (
    <Section title="Scheduled follow-ups">
      <ul className="space-y-2 text-sm">
        {query.data.map((task) => (
          <li key={task.id}>
            <span className="font-medium">{dateTime(task.run_at, timezone)}</span>
            <span className="block text-muted-foreground">{task.text ?? "Approved template"}</span>
          </li>
        ))}
      </ul>
      <p className="text-xs text-muted-foreground">These stop by themselves if the customer replies, buys or opts out.</p>
      {canReply && (
        <Button
          size="sm" variant="outline" disabled={cancel.isPending}
          onClick={() => cancel.mutate({ path: `/conversations/${conversation.id}/followups`, method: "DELETE" })}
        >
          Cancel follow-ups
        </Button>
      )}
    </Section>
  );
}

function NotesSection({ conversation, canReply, timezone }: PartProps) {
  const members = useMembers().data;
  const [text, setText] = useState("");
  const notes = useLive<InternalNote>("conversation_notes", {
    where: [["conversation_id", "==", conversation.id]], orderBy: "created_at", limit: 50,
  });
  const add = useTenantChange({ onSuccess: () => setText("") });
  return (
    <Section title="Internal notes">
      {canReply && (
        <form
          className="space-y-2"
          onSubmit={(event) => {
            event.preventDefault();
            add.mutate({ path: `/conversations/${conversation.id}/notes`, method: "POST", body: { text: text.trim() } });
          }}
        >
          <Textarea
            aria-label="New note" placeholder="Only your team sees notes" className="min-h-16" maxLength={4000}
            value={text} onChange={(event) => setText(event.target.value)}
          />
          <Button type="submit" size="sm" variant="outline" disabled={add.isPending || !text.trim()}>Add note</Button>
        </form>
      )}
      {notes.error && <ErrorState error={notes.error} />}
      <ul className="space-y-3">
        {notes.items?.map((note) => (
          <li key={note.id} className="text-sm">
            <p className="break-words whitespace-pre-wrap">{note.text}</p>
            <p className="text-xs text-muted-foreground">
              {memberName(members, note.author)}, {dateTime(note.created_at, timezone)}
            </p>
          </li>
        ))}
      </ul>
    </Section>
  );
}
