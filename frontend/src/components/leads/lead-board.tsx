"use client";

import Link from "next/link";
import { useState } from "react";

import { StatusSelect, TemperatureBadge } from "@/components/leads/lead-fields";
import { ErrorState, Loading } from "@/components/ui/display";
import { useLive, useTenantChange } from "@/lib/data";
import { label, money } from "@/lib/format";
import { useBusiness } from "@/lib/session";
import { LEAD_STATUSES, type Lead, type LeadStatus } from "@/lib/types";
import { cn } from "@/lib/utils";

const LIMIT = 200;

/**
 * Cards can be dragged with a pointer. The status menu on every card does the same thing for
 * keyboard, touch and screen-reader users.
 */
export function LeadBoard() {
  const { can } = useBusiness();
  const live = useLive<Lead>("leads", { orderBy: "last_interaction_at", limit: LIMIT });
  const move = useTenantChange<Lead>();
  const [target, setTarget] = useState<LeadStatus | null>(null);
  const editable = can("leads:write");

  if (live.error) return <ErrorState error={live.error} />;
  if (!live.items) return <Loading />;
  const leads = live.items;

  function drop(id: string, status: LeadStatus) {
    setTarget(null);
    const lead = leads.find((l) => l.id === id);
    if (lead && lead.status !== status) move.mutate({ path: `/leads/${id}`, method: "PATCH", body: { status } });
  }

  return (
    <>
      {leads.length === LIMIT && (
        <p className="mb-3 text-sm text-muted-foreground">
          The board shows the {LIMIT} most recently active leads. Use the table to find older ones.
        </p>
      )}
      <div className="flex gap-3 overflow-x-auto pb-4" tabIndex={0} role="region" aria-label="Lead pipeline">
        {LEAD_STATUSES.map((status) => {
          const column = leads.filter((lead) => lead.status === status);
          return (
            <section
              key={status} aria-label={`${label(status)}, ${column.length} leads`}
              className={cn("w-72 shrink-0 rounded-lg bg-muted p-2", target === status && "outline-2 outline-ring")}
              onDragOver={(event) => {
                if (!editable) return;
                event.preventDefault();
                setTarget(status);
              }}
              onDragLeave={() => setTarget(null)}
              onDrop={(event) => {
                event.preventDefault();
                drop(event.dataTransfer.getData("text/plain"), status);
              }}
            >
              <h2 className="flex justify-between px-2 py-1.5 text-sm font-semibold">
                {label(status)} <span className="font-normal text-muted-foreground">{column.length}</span>
              </h2>
              <ul className="min-h-24 space-y-2">
                {column.map((lead) => (
                  <li
                    key={lead.id} draggable={editable} className="space-y-2 rounded-md border bg-surface p-3"
                    onDragStart={(event) => {
                      event.dataTransfer.setData("text/plain", lead.id);
                      event.dataTransfer.effectAllowed = "move";
                    }}
                  >
                    <Link href={`/app/leads?id=${lead.id}`} draggable={false} className="block truncate text-sm font-medium hover:underline">
                      {lead.name || lead.phone || "Unnamed lead"}
                    </Link>
                    <div className="flex flex-wrap items-center gap-2 text-sm">
                      <TemperatureBadge lead={lead} />
                      {lead.estimated_value_minor !== null && <span>{money(lead.estimated_value_minor, lead.currency)}</span>}
                    </div>
                    <p className="truncate text-xs text-muted-foreground">{lead.referral?.headline ?? label(lead.source)}</p>
                    {editable && <StatusSelect lead={lead} />}
                  </li>
                ))}
              </ul>
            </section>
          );
        })}
      </div>
    </>
  );
}
