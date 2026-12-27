"use client";

import { MoreHorizontal, Plus, Workflow } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { DataTable, pagesProps, type Column } from "@/components/data-table";
import { Button } from "@/components/ui/button";
import { Await, Badge, Empty, PageHeader, type Tone } from "@/components/ui/display";
import { Field, Input, Select } from "@/components/ui/form";
import { Confirm, Dialog, Menu, MenuContent, MenuItem, MenuTrigger, Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/overlay";
import { useBusinessProfile, useTenant, useTenantChange, useTenantPages } from "@/lib/data";
import { dateTime, label } from "@/lib/format";
import type { Automation, AutomationRun, Graph, Page } from "@/lib/types";
import { FOLLOWUP_GRAPH, STARTER_GRAPH, titleOf, TRIGGERS } from "@/lib/workflow";

const STATUS_TONES: Record<string, Tone> = {
  active: "success", paused: "person", draft: "neutral", running: "ai", completed: "success", failed: "danger", cancelled: "neutral",
};

export default function AutomationsPage() {
  const [adding, setAdding] = useState(false);
  return (
    <>
      <PageHeader title="Automations" description="Do something when a customer writes, goes quiet or buys.">
        <Button onClick={() => setAdding(true)}><Plus /> Create automation</Button>
      </PageHeader>
      <Tabs defaultValue="automations">
        <TabsList aria-label="View" className="mb-4">
          <TabsTrigger value="automations">Automations</TabsTrigger>
          <TabsTrigger value="runs">History</TabsTrigger>
        </TabsList>
        <TabsContent value="automations"><AutomationTable /></TabsContent>
        <TabsContent value="runs"><RunTable /></TabsContent>
      </Tabs>
      <Dialog open={adding} onOpenChange={setAdding} title="Create automation">
        <NewAutomation />
      </Dialog>
    </>
  );
}

function AutomationTable() {
  const timezone = useBusinessProfile().data?.timezone;
  const query = useTenantPages<Automation>("/automations");
  const change = useTenantChange();
  const [versionsOf, setVersionsOf] = useState<Automation | null>(null);

  const columns: Column<Automation>[] = [
    { header: "Name", cell: (row) => <Link href={`/app/automations/${row.id}`} className="font-medium hover:underline">{row.name}</Link> },
    { header: "Status", cell: (row) => <Badge tone={STATUS_TONES[row.status]}>{row.status === "draft" ? "Not published" : label(row.status)}</Badge> },
    { header: "Starts when", cell: (row) => (row.trigger ? TRIGGERS[row.trigger] : "Not published"), secondary: true },
    { header: "Version", cell: (row) => row.version || "None", numeric: true, secondary: true },
    { header: "Changed", cell: (row) => dateTime(row.updated_at, timezone), secondary: true },
    {
      header: "Actions",
      cell: (row) => (
        <div className="flex items-center gap-1">
          {row.live && (
            <Button
              variant="outline" size="sm" disabled={change.isPending}
              onClick={() => change.mutate({ path: `/automations/${row.id}/${row.status === "paused" ? "resume" : "pause"}`, method: "POST" })}
            >
              {row.status === "paused" ? "Resume" : "Pause"}
            </Button>
          )}
          <Confirm
            title={`Delete ${row.name}?`} action="Delete automation"
            description="It stops running and its scheduled follow-ups are cancelled. This cannot be undone."
            onConfirm={() => change.mutate({ path: `/automations/${row.id}`, method: "DELETE" })}
          >
            <Button variant="ghost" size="sm">Delete</Button>
          </Confirm>
          <Menu>
            <MenuTrigger asChild>
              <Button variant="ghost" size="icon" aria-label={`More for ${row.name}`}><MoreHorizontal /></Button>
            </MenuTrigger>
            <MenuContent>
              <MenuItem onSelect={() => setVersionsOf(row)}>See versions</MenuItem>
            </MenuContent>
          </Menu>
        </div>
      ),
    },
  ];

  return (
    <>
      <DataTable
        caption="Automations" columns={columns} rowKey={(row) => row.id} {...pagesProps(query)}
        empty={<Empty icon={Workflow} title="No automations yet">Start with a follow-up for customers who stop replying.</Empty>}
      />
      <Dialog open={Boolean(versionsOf)} onOpenChange={(open) => !open && setVersionsOf(null)} title={`Versions of ${versionsOf?.name ?? ""}`}>
        {versionsOf && <Versions automation={versionsOf} timezone={timezone} />}
      </Dialog>
    </>
  );
}

interface Version {
  id: string;
  version: number;
  graph: Graph;
  created_at: string;
}

function Versions({ automation, timezone }: { automation: Automation; timezone?: string }) {
  const router = useRouter();
  const query = useTenant<Page<Version>>(`/automations/${automation.id}/versions`);
  const restore = useTenantChange({
    success: "Copied to the draft. Publish it to make it live.",
    onSuccess: () => router.push(`/app/automations/${automation.id}`),
  });
  return (
    <Await query={query} rows={2}>
      {({ items }) =>
        items.length ? (
          <ul className="divide-y">
            {items.map((item) => (
              <li key={item.id} className="flex items-center justify-between gap-3 py-3 text-sm">
                <span>
                  <span className="block font-medium">Version {item.version}{item.version === automation.version && ", live"}</span>
                  <span className="text-muted-foreground">{dateTime(item.created_at, timezone)}, {item.graph.nodes.length} steps</span>
                </span>
                <Button
                  variant="outline" size="sm" disabled={restore.isPending}
                  onClick={() =>
                    restore.mutate({ path: `/automations/${automation.id}`, method: "PUT", body: { name: automation.name, draft: item.graph } })
                  }
                >
                  Copy to draft
                </Button>
              </li>
            ))}
          </ul>
        ) : (
          <Empty title="Not published yet">Each time you publish, that version is kept here.</Empty>
        )
      }
    </Await>
  );
}

function RunTable() {
  const timezone = useBusinessProfile().data?.timezone;
  const query = useTenantPages<AutomationRun>("/automation-runs", undefined, { refetchInterval: 15_000 });
  const cancel = useTenantChange({ success: "Run cancelled" });
  const [open, setOpen] = useState<AutomationRun | null>(null);
  const columns: Column<AutomationRun>[] = [
    {
      header: "Automation",
      cell: (row) => <button type="button" className="text-left font-medium hover:underline" onClick={() => setOpen(row)}>{row.automation_name}</button>,
    },
    { header: "Result", cell: (row) => <Badge tone={STATUS_TONES[row.status]}>{label(row.status)}</Badge> },
    { header: "Started by", cell: (row) => TRIGGERS[row.event_type], secondary: true },
    { header: "Version", cell: (row) => row.version, numeric: true, secondary: true },
    { header: "Started", cell: (row) => dateTime(row.created_at, timezone) },
  ];
  return (
    <>
      <DataTable
        caption="Automation history" columns={columns} rowKey={(row) => row.id} {...pagesProps(query)}
        empty={<Empty title="Nothing has run yet">Each run is listed here, with the result of every step.</Empty>}
      />
      <Dialog open={Boolean(open)} onOpenChange={(value) => !value && setOpen(null)} title={open?.automation_name ?? ""} variant="side">
        {open && (
          <div className="space-y-4 text-sm">
            {open.error && <p role="alert" className="text-danger">{open.error}</p>}
            <RunSteps run={open} />
            <Button
              variant="outline" disabled={cancel.isPending}
              onClick={() => cancel.mutate({ path: `/automation-runs/${open.id}/cancel`, method: "POST" }, { onSuccess: () => setOpen(null) })}
            >
              Cancel run and its follow-ups
            </Button>
          </div>
        )}
      </Dialog>
    </>
  );
}

function RunSteps({ run }: { run: AutomationRun }) {
  const timezone = useBusinessProfile().data?.timezone;
  const versions = useTenant<Page<Version>>(`/automations/${run.automation_id}/versions`);
  // Steps are named from the version that ran, which can differ from the current draft.
  const graph = versions.data?.items.find((item) => item.version === run.version)?.graph;
  if (!run.steps.length) return <p>No steps have run.</p>;
  return (
    <ol className="space-y-3 border-l pl-4">
      {run.steps.map((step) => {
        const node = graph?.nodes.find((n) => n.id === step.node_id);
        return (
          <li key={step.node_id}>
            <p className="font-medium">{node ? titleOf(node) : step.node_id}</p>
            <p>{label(step.outcome)}</p>
            <p className="text-xs text-muted-foreground">{dateTime(step.at, timezone)}</p>
          </li>
        );
      })}
    </ol>
  );
}

function NewAutomation() {
  const router = useRouter();
  const [name, setName] = useState("");
  const [start, setStart] = useState("followup");
  const create = useTenantChange<Automation>({ onSuccess: (automation) => router.push(`/app/automations/${automation.id}`) });
  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault();
        create.mutate({
          path: "/automations", method: "POST",
          body: { name: name.trim(), draft: start === "followup" ? FOLLOWUP_GRAPH : STARTER_GRAPH },
        });
      }}
    >
      <Field label="Name"><Input required maxLength={120} value={name} onChange={(event) => setName(event.target.value)} /></Field>
      <Field label="Start from" hint="You can change every step. Nothing runs until you publish.">
        <Select value={start} onChange={(event) => setStart(event.target.value)}>
          <option value="followup">Follow up after 2 hours</option>
          <option value="simple">Notify the team about a message</option>
        </Select>
      </Field>
      <Button type="submit" disabled={create.isPending || !name.trim()}>Create automation</Button>
    </form>
  );
}
