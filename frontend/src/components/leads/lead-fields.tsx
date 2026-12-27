"use client";

import { Flame, Snowflake, Thermometer, X } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Badge, type Tone } from "@/components/ui/display";
import { Input, Select } from "@/components/ui/form";
import { memberName, useMembers, useTenantChange } from "@/lib/data";
import { label } from "@/lib/format";
import { useBusiness } from "@/lib/session";
import { LEAD_STATUSES, type Lead, type Temperature } from "@/lib/types";

const TEMPERATURES: Record<Temperature, { icon: typeof Flame; tone: Tone }> = {
  hot: { icon: Flame, tone: "danger" },
  warm: { icon: Thermometer, tone: "neutral" },
  cold: { icon: Snowflake, tone: "neutral" },
};

export function TemperatureBadge({ lead }: { lead: Pick<Lead, "temperature" | "score"> }) {
  const { icon: Icon, tone } = TEMPERATURES[lead.temperature];
  return (
    <Badge tone={tone}>
      <Icon aria-hidden className="size-3" />
      {label(lead.temperature)}, {lead.score}
    </Badge>
  );
}

function useLeadChange(lead: Lead, success?: string) {
  const change = useTenantChange<Lead>({ success });
  return {
    pending: change.isPending,
    save: (body: Partial<Lead>) => change.mutate({ path: `/leads/${lead.id}`, method: "PATCH", body }),
  };
}

export function StatusSelect({ lead, id }: { lead: Lead; id?: string }) {
  const { can } = useBusiness();
  const { save, pending } = useLeadChange(lead);
  return (
    <Select
      id={id} value={lead.status} disabled={!can("leads:write") || pending} aria-label={`Status of ${lead.name || "lead"}`}
      onChange={(event) => save({ status: event.target.value as Lead["status"] })}
    >
      {LEAD_STATUSES.map((status) => (
        <option key={status} value={status}>{label(status)}</option>
      ))}
    </Select>
  );
}

interface AssigneeProps {
  value: string | null;
  onChange: (uid: string | null) => void;
  disabled?: boolean;
  label: string;
}

export function AssigneeSelect({ value, onChange, disabled, label: name }: AssigneeProps) {
  const members = useMembers();
  const known = !value || members.data?.some((m) => m.uid === value);
  return (
    <Select aria-label={name} value={value ?? ""} disabled={disabled} onChange={(event) => onChange(event.target.value || null)}>
      <option value="">Unassigned</option>
      {!known && <option value={value ?? ""}>{members.data ? memberName(members.data, value) : "Loading"}</option>}
      {members.data?.map((member) => (
        <option key={member.uid} value={member.uid}>{memberName(members.data, member.uid)}</option>
      ))}
    </Select>
  );
}

export function LeadAssignee({ lead }: { lead: Lead }) {
  const { can } = useBusiness();
  const { save, pending } = useLeadChange(lead);
  return (
    <AssigneeSelect
      label="Assigned to" value={lead.assigned_to} disabled={!can("leads:write") || pending}
      onChange={(uid) => save({ assigned_to: uid })}
    />
  );
}

export function TagEditor({ lead }: { lead: Lead }) {
  const { can } = useBusiness();
  const { save, pending } = useLeadChange(lead);
  const [text, setText] = useState("");
  const editable = can("leads:write");

  function add() {
    const tag = text.trim();
    if (tag && !lead.tags.includes(tag)) save({ tags: [...lead.tags, tag] });
    setText("");
  }

  return (
    <div className="space-y-2">
      <ul className="flex flex-wrap gap-1.5" aria-label="Tags">
        {lead.tags.map((tag) => (
          <li key={tag}>
            <Badge>
              {tag}
              {editable && (
                <button
                  type="button" className="-mr-1 grid size-6 place-items-center" disabled={pending} aria-label={`Remove tag ${tag}`}
                  onClick={() => save({ tags: lead.tags.filter((t) => t !== tag) })}
                >
                  <X aria-hidden className="size-3" />
                </button>
              )}
            </Badge>
          </li>
        ))}
        {!lead.tags.length && !editable && <li className="text-sm text-muted-foreground">No tags</li>}
      </ul>
      {editable && lead.tags.length < 20 && (
        <form
          className="flex gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            add();
          }}
        >
          <Input aria-label="New tag" placeholder="New tag" value={text} maxLength={40} onChange={(e) => setText(e.target.value)} />
          <Button type="submit" variant="outline" disabled={pending || !text.trim()}>Add tag</Button>
        </form>
      )}
    </div>
  );
}

/** Details the AI noticed in the conversation. Nothing changes until a person accepts them. */
export function SuggestedDetails({ lead }: { lead: Lead }) {
  const { can } = useBusiness();
  const { save, pending } = useLeadChange(lead, "Details saved");
  const acceptable = (["name", "email"] as const).filter(
    (field) => lead.suggested_details[field] && lead.suggested_details[field] !== lead[field],
  );
  const location = lead.suggested_details.location;
  if (!acceptable.length && !location) return null;
  return (
    <div className="space-y-2 rounded-md bg-ai-soft p-3 text-sm">
      <p className="font-medium">The AI noticed</p>
      {acceptable.map((field) => (
        <div key={field} className="flex items-center justify-between gap-2">
          <span className="min-w-0 break-words">{label(field)}: {lead.suggested_details[field]}</span>
          {can("leads:write") && (
            <Button size="sm" variant="outline" disabled={pending} onClick={() => save({ [field]: lead.suggested_details[field] })}>
              Use {field}
            </Button>
          )}
        </div>
      ))}
      {location && <p>Location: {location}</p>}
    </div>
  );
}
