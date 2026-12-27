"use client";

import { useMutation } from "@tanstack/react-query";
import { Download, Trash2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";

import { DataTable, pagesProps, type Column } from "@/components/data-table";
import { Button } from "@/components/ui/button";
import { Await, Badge, Empty, PageHeader, SimulatedBadge, type Tone } from "@/components/ui/display";
import { Field, Input, Select } from "@/components/ui/form";
import { Confirm, Dialog } from "@/components/ui/overlay";
import { download } from "@/lib/api";
import { useBusinessProfile, useTenant, useTenantChange, useTenantPages } from "@/lib/data";
import { dateTime, label } from "@/lib/format";
import { useDebounced } from "@/lib/hooks";
import { useBusiness } from "@/lib/session";
import type { Consent, Customer } from "@/lib/types";
import { useRecord } from "@/lib/use-record";

const CONSENT: Record<Consent, { text: string; tone: Tone }> = {
  unknown: { text: "No consent", tone: "neutral" },
  inbound: { text: "Wrote first", tone: "neutral" },
  opted_in: { text: "Opted in", tone: "success" },
  opted_out: { text: "Opted out", tone: "danger" },
};

export default function CustomersPage() {
  const { id, open, close } = useRecord();
  const timezone = useBusinessProfile().data?.timezone;
  const [text, setText] = useState("");
  const search = useDebounced(text.trim());
  const query = useTenantPages<Customer>("/customers", { search });

  const columns: Column<Customer>[] = [
    {
      header: "Name",
      cell: (row) => (
        <button type="button" onClick={() => open(row.id)} className="text-left font-medium hover:underline">
          {row.name || "Unnamed customer"}
        </button>
      ),
    },
    { header: "Phone", cell: (row) => row.phone ?? "Not shared" },
    { header: "Email", cell: (row) => row.email ?? "Not given", secondary: true },
    { header: "Language", cell: (row) => (row.language ? label(row.language) : "Not known"), secondary: true },
    { header: "Consent", cell: (row) => <Badge tone={CONSENT[row.consent].tone}>{CONSENT[row.consent].text}</Badge> },
    { header: "Last message", cell: (row) => dateTime(row.last_inbound_at, timezone), secondary: true },
  ];

  return (
    <>
      <PageHeader title="Customers" description="People who have written to you, or whom your team has added." />
      <Input
        type="search" aria-label="Search customers" placeholder="Name, phone or email" className="mb-4 max-w-sm"
        value={text} onChange={(event) => setText(event.target.value)}
      />
      <DataTable
        caption="Customers" columns={columns} rowKey={(row) => row.id} {...pagesProps(query)}
        empty={
          <Empty title={search ? "No matches" : "No customers yet"}>
            {search ? "Try the start of a name, or a full phone number." : "Customers are added when they message you."}
          </Empty>
        }
      />
      <Dialog open={Boolean(id)} onOpenChange={(value) => !value && close()} title="Customer" variant="side">
        {id && <CustomerDetail key={id} id={id} timezone={timezone} onDeleted={close} />}
      </Dialog>
    </>
  );
}

interface DetailProps {
  id: string;
  timezone?: string;
  onDeleted: () => void;
}

function CustomerDetail({ id, timezone, onDeleted }: DetailProps) {
  const { can, base } = useBusiness();
  const query = useTenant<Customer>(`/customers/${id}`);
  const remove = useTenantChange({ success: "Customer and conversations deleted", onSuccess: onDeleted });
  const exportData = useMutation({
    mutationFn: () => download(`${base}/customers/${id}/export`, `customer-${id}.json`),
    onError: (error) => toast.error(error.message),
  });
  return (
    <Await query={query}>
      {(customer) => (
        <div className="space-y-6">
          {customer.is_synthetic && <SimulatedBadge>Synthetic customer</SimulatedBadge>}
          <EditCustomer key={`${customer.name}|${customer.email}`} customer={customer} editable={can("customers:write")} />
          <section className="space-y-3">
            <h3 className="font-semibold">Consent</h3>
            <div className="text-sm">
              <Badge tone={CONSENT[customer.consent].tone}>{CONSENT[customer.consent].text}</Badge>
              <p className="mt-2 text-muted-foreground">
                {customer.consent_source
                  ? `${customer.consent_source}, ${dateTime(customer.consent_at, timezone)}`
                  : "Nothing is recorded, so this customer cannot be messaged first."}
              </p>
            </div>
            {can("customers:write") && <ConsentForm key={customer.consent} customer={customer} />}
          </section>
          {customer.active_lead_id && (
            <Button asChild variant="outline" size="sm">
              <Link href={`/app/leads?id=${customer.active_lead_id}`}>Open lead</Link>
            </Button>
          )}
          <section className="flex flex-wrap gap-2 border-t pt-4">
            {can("data:export") && (
              <Button variant="outline" disabled={exportData.isPending} onClick={() => exportData.mutate()}>
                <Download /> Export data
              </Button>
            )}
            {can("customers:delete") && (
              <Confirm
                title={`Delete ${customer.name || "this customer"}?`}
                description="This permanently erases the customer, their leads, messages, notes and files. Orders are kept for your accounts, without personal details. It cannot be undone."
                action="Delete customer" onConfirm={() => remove.mutate({ path: `/customers/${id}`, method: "DELETE" })}
              >
                <Button variant="danger" disabled={remove.isPending}><Trash2 /> Delete customer</Button>
              </Confirm>
            )}
          </section>
        </div>
      )}
    </Await>
  );
}

function EditCustomer({ customer, editable }: { customer: Customer; editable: boolean }) {
  const [name, setName] = useState(customer.name);
  const [email, setEmail] = useState(customer.email ?? "");
  const save = useTenantChange({ success: "Customer saved" });
  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault();
        save.mutate({ path: `/customers/${customer.id}`, method: "PATCH", body: { name: name.trim(), email: email.trim() || null } });
      }}
    >
      <Field label="Name"><Input required maxLength={120} disabled={!editable} value={name} onChange={(e) => setName(e.target.value)} /></Field>
      <Field label="Email"><Input type="email" disabled={!editable} value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
      <Field label="Phone" hint="The number identifies the customer, so it cannot be changed.">
        <Input readOnly value={customer.phone ?? "Not shared"} />
      </Field>
      {editable && <Button type="submit" variant="outline" disabled={save.isPending || !name.trim()}>Save customer</Button>}
    </form>
  );
}

function ConsentForm({ customer }: { customer: Customer }) {
  const [status, setStatus] = useState(customer.consent === "opted_out" ? "opted_in" : "opted_out");
  const [source, setSource] = useState("");
  const save = useTenantChange({ success: "Consent recorded", onSuccess: () => setSource("") });
  return (
    <form
      className="space-y-3"
      onSubmit={(event) => {
        event.preventDefault();
        save.mutate({ path: `/customers/${customer.id}/consent`, method: "PUT", body: { status, source: source.trim() } });
      }}
    >
      <Field label="Record a change">
        <Select value={status} onChange={(event) => setStatus(event.target.value)}>
          <option value="opted_out">Customer opted out</option>
          <option value="opted_in">Customer opted in</option>
        </Select>
      </Field>
      <Field label="Where and how they said so" hint="Kept as evidence. For example: asked by phone on 3 March.">
        <Input required minLength={3} maxLength={200} value={source} onChange={(event) => setSource(event.target.value)} />
      </Field>
      <Button type="submit" variant="outline" disabled={save.isPending || source.trim().length < 3}>Record consent</Button>
    </form>
  );
}
