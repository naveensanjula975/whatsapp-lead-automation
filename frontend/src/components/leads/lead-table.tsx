"use client";

import Link from "next/link";
import { useState } from "react";

import { DataTable, pagesProps, type Column } from "@/components/data-table";
import { TemperatureBadge } from "@/components/leads/lead-fields";
import { Button } from "@/components/ui/button";
import { Badge, Empty } from "@/components/ui/display";
import { Input, Select } from "@/components/ui/form";
import { memberName, useBusinessProfile, useMembers, useTenantPages } from "@/lib/data";
import { dateTime, label, money } from "@/lib/format";
import { useDebounced } from "@/lib/hooks";
import { LEAD_SOURCES, LEAD_STATUSES, type Lead } from "@/lib/types";

const NO_FILTERS = {
  search: "", status: "", temperature: "", source: "", assigned_to: "", tag: "", sort: "last_interaction_at",
};

export function LeadTable() {
  const members = useMembers().data;
  const timezone = useBusinessProfile().data?.timezone;
  const [filters, setFilters] = useState(NO_FILTERS);
  const set = (change: Partial<typeof NO_FILTERS>) => setFilters((current) => ({ ...current, ...change }));
  const query = useTenantPages<Lead>("/leads", useDebounced(filters));
  const filtered = Object.entries(filters).some(([key, value]) => key !== "sort" && value);

  const columns: Column<Lead>[] = [
    {
      header: "Name",
      cell: (lead) => (
        <Link href={`/app/leads?id=${lead.id}`} className="font-medium hover:underline">{lead.name || "Unnamed lead"}</Link>
      ),
    },
    { header: "Phone", cell: (lead) => lead.phone ?? "Not shared", secondary: true },
    { header: "Status", cell: (lead) => label(lead.status) },
    { header: "Score", cell: (lead) => <TemperatureBadge lead={lead} /> },
    { header: "Source", cell: (lead) => label(lead.source), secondary: true },
    { header: "Assigned to", cell: (lead) => memberName(members, lead.assigned_to), secondary: true },
    {
      header: "Tags", secondary: true,
      cell: (lead) => <span className="flex flex-wrap gap-1">{lead.tags.map((tag) => <Badge key={tag}>{tag}</Badge>)}</span>,
    },
    {
      header: "Est. value", numeric: true, secondary: true,
      cell: (lead) => (lead.estimated_value_minor === null ? "Not set" : money(lead.estimated_value_minor, lead.currency)),
    },
    { header: "Last active", cell: (lead) => dateTime(lead.last_interaction_at, timezone), secondary: true },
  ];

  return (
    <div className="space-y-4">
      <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4" role="search" aria-label="Filter leads">
        <Input
          type="search" aria-label="Search leads" placeholder="Name, phone or email" value={filters.search}
          // The server can match either a search or a tag, not both.
          onChange={(event) => set({ search: event.target.value, tag: "" })}
        />
        <Select aria-label="Status" value={filters.status} onChange={(event) => set({ status: event.target.value })}>
          <option value="">Any status</option>
          {LEAD_STATUSES.map((status) => <option key={status} value={status}>{label(status)}</option>)}
        </Select>
        <Select aria-label="Temperature" value={filters.temperature} onChange={(event) => set({ temperature: event.target.value })}>
          <option value="">Any temperature</option>
          {["hot", "warm", "cold"].map((value) => <option key={value} value={value}>{label(value)}</option>)}
        </Select>
        <Select aria-label="Source" value={filters.source} onChange={(event) => set({ source: event.target.value })}>
          <option value="">Any source</option>
          {LEAD_SOURCES.map((source) => <option key={source} value={source}>{label(source)}</option>)}
        </Select>
        <Select aria-label="Assigned to" value={filters.assigned_to} onChange={(event) => set({ assigned_to: event.target.value })}>
          <option value="">Anyone</option>
          {members?.map((member) => <option key={member.uid} value={member.uid}>{memberName(members, member.uid)}</option>)}
        </Select>
        <Input aria-label="Tag" placeholder="Exact tag" value={filters.tag} onChange={(event) => set({ tag: event.target.value, search: "" })} />
        <Select aria-label="Sort by" value={filters.sort} onChange={(event) => set({ sort: event.target.value })}>
          <option value="last_interaction_at">Most recently active</option>
          <option value="created_at">Newest</option>
          <option value="score">Highest score</option>
        </Select>
        {filtered && <Button variant="ghost" onClick={() => setFilters({ ...NO_FILTERS, sort: filters.sort })}>Clear filters</Button>}
      </div>
      <DataTable
        caption="Leads" columns={columns} rowKey={(lead) => lead.id} {...pagesProps(query)}
        empty={
          <Empty title={filtered ? "No leads match these filters" : "No leads yet"}>
            {filtered ? "Clear a filter to see more." : "Leads appear when customers message you, or add one yourself."}
          </Empty>
        }
      />
    </div>
  );
}
