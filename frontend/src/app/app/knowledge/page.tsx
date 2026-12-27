"use client";

import { BookOpen, FileUp, Globe, Trash2, Type } from "lucide-react";
import Link from "next/link";
import { useRef, useState } from "react";
import { toast } from "sonner";

import { DataTable, pagesProps, type Column } from "@/components/data-table";
import { Button } from "@/components/ui/button";
import { Badge, Empty, PageHeader } from "@/components/ui/display";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { Confirm, Dialog } from "@/components/ui/overlay";
import { useBusinessProfile, useTenantChange, useTenantPages } from "@/lib/data";
import { bytes, dateTime, label } from "@/lib/format";
import type { KnowledgeDocument } from "@/lib/types";

export default function KnowledgePage() {
  const timezone = useBusinessProfile().data?.timezone;
  const [dialog, setDialog] = useState<"text" | "website" | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  // Refreshed often enough to show when processing has finished.
  const query = useTenantPages<KnowledgeDocument>("/knowledge", undefined, { refetchInterval: 10_000 });
  const upload = useTenantChange({ success: "File added. Processing takes a moment." });
  const remove = useTenantChange({ success: "Item deleted" });

  function add(file: File) {
    if (file.size > 10 * 1024 * 1024) {
      toast.error("Choose a file smaller than 10 MB");
      return;
    }
    const body = new FormData();
    // Some systems label CSV files as spreadsheets, which the server rejects.
    const isCsv = file.name.toLowerCase().endsWith(".csv");
    body.append("file", isCsv ? new File([file], file.name, { type: "text/csv" }) : file);
    upload.mutate({ path: "/knowledge/files", method: "POST", body });
  }

  const columns: Column<KnowledgeDocument>[] = [
    {
      header: "Title",
      cell: (row) => (
        <span>
          <span className="block font-medium">{row.title}</span>
          {row.error && <span className="block text-danger">{row.error}</span>}
        </span>
      ),
    },
    { header: "Type", cell: (row) => label(row.kind), secondary: true },
    {
      header: "Status",
      cell: (row) => (
        <Badge tone={row.status === "ready" ? "success" : row.status === "failed" ? "danger" : "neutral"}>{label(row.status)}</Badge>
      ),
    },
    { header: "Size", cell: (row) => bytes(row.size_bytes), numeric: true, secondary: true },
    { header: "Added", cell: (row) => dateTime(row.created_at, timezone), secondary: true },
    {
      header: "Actions",
      cell: (row) => (
        <Confirm
          title={`Delete ${row.title}?`} description="The AI stops using it straight away. This cannot be undone." action="Delete item"
          onConfirm={() => remove.mutate({ path: `/knowledge/${row.id}`, method: "DELETE" })}
        >
          <Button variant="ghost" size="icon" aria-label={`Delete ${row.title}`}><Trash2 /></Button>
        </Confirm>
      ),
    },
  ];

  return (
    <>
      <PageHeader title="Knowledge base" description="The AI answers from these items, your products and your business settings. If the answer is not there, it asks a person.">
        <input
          ref={fileInput} type="file" accept=".pdf,.csv,application/pdf,text/csv" className="hidden"
          onChange={(event) => {
            const file = event.target.files?.[0];
            if (file) add(file);
            event.target.value = "";
          }}
        />
        <Button variant="outline" onClick={() => setDialog("website")}><Globe /> Import web page</Button>
        <Button variant="outline" disabled={upload.isPending} onClick={() => fileInput.current?.click()}>
          <FileUp /> {upload.isPending ? "Uploading" : "Upload PDF or CSV"}
        </Button>
        <Button onClick={() => setDialog("text")}><Type /> Write text</Button>
      </PageHeader>
      <p className="mb-4 text-sm text-muted-foreground">
        Opening hours, delivery charges and return policy belong in{" "}
        <Link href="/app/settings" className="text-primary underline underline-offset-4">Business settings</Link>.
      </p>
      <DataTable
        caption="Knowledge base" columns={columns} rowKey={(row) => row.id} {...pagesProps(query)}
        empty={<Empty icon={BookOpen} title="Nothing here yet">Begin with the five questions customers ask most often.</Empty>}
      />
      <Dialog open={dialog === "text"} onOpenChange={(open) => !open && setDialog(null)} title="Write text">
        <TextForm onDone={() => setDialog(null)} />
      </Dialog>
      <Dialog open={dialog === "website"} onOpenChange={(open) => !open && setDialog(null)} title="Import web page">
        <WebsiteForm onDone={() => setDialog(null)} />
      </Dialog>
    </>
  );
}

function TextForm({ onDone }: { onDone: () => void }) {
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [kind, setKind] = useState("faq");
  const add = useTenantChange({ success: "Text added", onSuccess: onDone });
  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault();
        add.mutate({ path: "/knowledge/text", method: "POST", body: { title: title.trim(), text, kind } });
      }}
    >
      <Field label="Title"><Input required maxLength={200} value={title} onChange={(event) => setTitle(event.target.value)} /></Field>
      <Field label="Type">
        <Select value={kind} onChange={(event) => setKind(event.target.value)}>
          <option value="faq">Questions and answers</option>
          <option value="text">General information</option>
        </Select>
      </Field>
      <Field label="Text" hint="Leave out passwords, and anything a customer should not read.">
        <Textarea required maxLength={100_000} className="min-h-48" value={text} onChange={(event) => setText(event.target.value)} />
      </Field>
      <Button type="submit" disabled={add.isPending || !title.trim() || !text.trim()}>Add text</Button>
    </form>
  );
}

function WebsiteForm({ onDone }: { onDone: () => void }) {
  const [url, setUrl] = useState("");
  const add = useTenantChange({ success: "Page added. Processing takes a moment.", onSuccess: onDone });
  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault();
        add.mutate({ path: "/knowledge/websites", method: "POST", body: { url: url.trim() } });
      }}
    >
      <Field label="Address" hint="One public page is imported. It is not updated when the page changes.">
        <Input type="url" required placeholder="https://" value={url} onChange={(event) => setUrl(event.target.value)} />
      </Field>
      <Button type="submit" disabled={add.isPending || !url.trim()}>Import page</Button>
    </form>
  );
}
