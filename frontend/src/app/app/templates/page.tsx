"use client";

import { FileText, Plus, RefreshCw } from "lucide-react";
import { useState } from "react";

import { DataTable, pagesProps, type Column } from "@/components/data-table";
import { fillTemplate } from "@/components/inbox/template-dialog";
import { Button } from "@/components/ui/button";
import { Badge, Empty, PageHeader, SimulatedBadge, type Tone } from "@/components/ui/display";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { Dialog } from "@/components/ui/overlay";
import { useTenant, useTenantChange, useTenantPages } from "@/lib/data";
import { label } from "@/lib/format";
import { useBusiness } from "@/lib/session";
import type { Integrations, MessageTemplate, WhatsAppNumber } from "@/lib/types";

const TONES: Record<MessageTemplate["status"], Tone> = {
  approved: "success", pending: "person", draft: "neutral", rejected: "danger", paused: "danger", disabled: "danger",
};

export default function TemplatesPage() {
  const { can } = useBusiness();
  const manage = can("integrations:manage");
  const [adding, setAdding] = useState(false);
  const query = useTenantPages<MessageTemplate>("/templates");
  const integrations = useTenant<Integrations>("/integrations", undefined, { enabled: manage });
  const sync = useTenantChange<{ synced: number }>({ success: "Templates updated from Meta" });
  const numbers = integrations.data?.whatsapp_numbers ?? [];

  const columns: Column<MessageTemplate>[] = [
    { header: "Name", cell: (row) => <span className="font-medium">{row.name}</span> },
    { header: "Message", cell: (row) => <span className="line-clamp-2 max-w-md">{row.body}</span>, secondary: true },
    { header: "Category", cell: (row) => label(row.category.toLowerCase()), secondary: true },
    { header: "Language", cell: (row) => row.language },
    {
      header: "Status",
      cell: (row) => (
        <span>
          <Badge tone={TONES[row.status]}>{label(row.status)}</Badge>
          {row.rejection_reason && <span className="mt-1 block text-danger">{row.rejection_reason}</span>}
        </span>
      ),
    },
  ];

  return (
    <>
      <PageHeader title="Message templates" description="After 24 hours without a reply, WhatsApp accepts only templates that Meta has approved.">
        {integrations.data?.whatsapp_is_mock && <SimulatedBadge>Simulated approval</SimulatedBadge>}
        {manage && numbers[0] && (
          <Button
            variant="outline" disabled={sync.isPending}
            onClick={() => {
              // Numbers in the same WhatsApp account share their templates.
              const accounts = new Map(numbers.map((number) => [number.waba_id, number.id]));
              accounts.forEach((id) => sync.mutate({ path: `/templates/sync/${id}`, method: "POST" }));
            }}
          >
            <RefreshCw /> Update from Meta
          </Button>
        )}
        {manage && <Button disabled={!numbers.length} onClick={() => setAdding(true)}><Plus /> Create template</Button>}
      </PageHeader>
      <DataTable
        caption="Message templates" columns={columns} rowKey={(row) => row.id} {...pagesProps(query)}
        empty={
          <Empty icon={FileText} title="No templates yet">
            {manage && !numbers.length ? "Connect a WhatsApp number under Integrations first." : "Create one to reach customers after the 24-hour window closes."}
          </Empty>
        }
      />
      <Dialog open={adding} onOpenChange={setAdding} title="Create template" description="Meta reviews every template, which can take a day or more.">
        <TemplateForm numbers={numbers} onDone={() => setAdding(false)} />
      </Dialog>
    </>
  );
}

function TemplateForm({ numbers, onDone }: { numbers: WhatsAppNumber[]; onDone: () => void }) {
  const [form, setForm] = useState({
    name: "", language: "en", category: "UTILITY", body: "", phone_number_id: numbers[0]?.id ?? "",
  });
  const [examples, setExamples] = useState<string[]>([]);
  const create = useTenantChange({ success: "Template sent to Meta for review", onSuccess: onDone });
  const set = (change: Partial<typeof form>) => setForm({ ...form, ...change });
  const found = new Set([...form.body.matchAll(/\{\{(\d+)\}\}/g)].map((match) => Number(match[1])));
  const count = found.size;
  const ordered = Array.from({ length: count }, (_, i) => i + 1).every((n) => found.has(n));
  const values = Array.from({ length: count }, (_, i) => examples[i] ?? "");

  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault();
        create.mutate({ path: "/templates", method: "POST", body: { ...form, examples: values.map((v) => v.trim()) } });
      }}
    >
      <Field label="Name" hint="Small letters, numbers and underscores, such as order_ready">
        <Input required pattern="[a-z0-9_]+" maxLength={512} value={form.name} onChange={(event) => set({ name: event.target.value })} />
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Language">
          <Select value={form.language} onChange={(event) => set({ language: event.target.value })}>
            <option value="en">English</option>
            <option value="en_US">English (US)</option>
            <option value="si_LK">Sinhala</option>
            <option value="ta">Tamil</option>
          </Select>
        </Field>
        <Field label="Category">
          <Select value={form.category} onChange={(event) => set({ category: event.target.value })}>
            <option value="UTILITY">Utility</option>
            <option value="MARKETING">Marketing</option>
          </Select>
        </Field>
      </div>
      <p className="text-sm text-muted-foreground">
        {form.category === "UTILITY"
          ? "Utility is for something the customer already asked for, such as an order. Meta may move promotions to Marketing."
          : "Marketing is sent only to customers who opted in, within your weekly limit."}
      </p>
      {numbers.length > 1 && (
        <Field label="WhatsApp number">
          <Select value={form.phone_number_id} onChange={(event) => set({ phone_number_id: event.target.value })}>
            {numbers.map((number) => <option key={number.id} value={number.id}>{number.display_phone_number || number.id}</option>)}
          </Select>
        </Field>
      )}
      <Field
        label="Message" hint="Use {{1}}, {{2}} and so on for text you fill in each time."
        error={ordered ? undefined : "Number the variables in order, starting with {{1}}"}
      >
        <Textarea required maxLength={1024} value={form.body} onChange={(event) => set({ body: event.target.value })} />
      </Field>
      {ordered && values.map((value, index) => (
        <Field key={index} label={`Example for {{${index + 1}}}`} hint={index === 0 ? "Meta uses examples to review the template" : undefined}>
          <Input required maxLength={200} value={value} onChange={(event) => setExamples(values.map((v, i) => (i === index ? event.target.value : v)))} />
        </Field>
      ))}
      {form.body && <p className="rounded-md bg-muted p-3 text-sm whitespace-pre-wrap">{fillTemplate(form.body, values)}</p>}
      <Button type="submit" disabled={create.isPending || !ordered}>Send for review</Button>
    </form>
  );
}
