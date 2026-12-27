"use client";

import { useState } from "react";

import type { OutgoingContent } from "@/components/inbox/composer";
import { Button } from "@/components/ui/button";
import { Await, Empty } from "@/components/ui/display";
import { Field, Input, Select } from "@/components/ui/form";
import { Dialog } from "@/components/ui/overlay";
import { useTenant } from "@/lib/data";
import type { MessageTemplate, Page } from "@/lib/types";

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onSend: (content: OutgoingContent) => void;
  busy: boolean;
}

export function TemplateDialog({ open, onOpenChange, onSend, busy }: Props) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Choose template" description="Only templates that Meta has approved can be sent.">
      <TemplateForm onSend={onSend} busy={busy} />
    </Dialog>
  );
}

export function fillTemplate(body: string, values: string[]) {
  return body.replace(/\{\{(\d+)\}\}/g, (placeholder, index: string) => values[Number(index) - 1] || placeholder);
}

function TemplateForm({ onSend, busy }: Pick<Props, "onSend" | "busy">) {
  const query = useTenant<Page<MessageTemplate>>("/templates");
  const [selected, setSelected] = useState("");
  const [values, setValues] = useState<string[]>([]);
  return (
    <Await query={query} rows={2}>
      {({ items }) => {
        const approved = items.filter((t) => t.status === "approved");
        if (!approved.length) {
          return <Empty title="No approved templates">Create one under Message templates. Meta reviews it before it can be sent.</Empty>;
        }
        const template = approved.find((t) => t.id === selected);
        const variables = Array.from({ length: template?.variable_count ?? 0 }, (_, i) => values[i] ?? "");
        return (
          <form
            className="space-y-4"
            onSubmit={(event) => {
              event.preventDefault();
              if (template) onSend({ kind: "template", template_id: template.id, variables: variables.map((v) => v.trim()) });
            }}
          >
            <Field label="Template" hint={template?.category === "MARKETING" ? "Marketing templates need the customer's opt-in." : undefined}>
              <Select
                value={selected}
                onChange={(event) => {
                  setSelected(event.target.value);
                  setValues([]);
                }}
              >
                <option value="">Select a template</option>
                {approved.map((t) => (
                  <option key={t.id} value={t.id}>{t.name} ({t.language})</option>
                ))}
              </Select>
            </Field>
            {variables.map((value, index) => (
              <Field key={index} label={`Value for {{${index + 1}}}`}>
                <Input
                  value={value} required maxLength={1000}
                  onChange={(event) => setValues(variables.map((v, i) => (i === index ? event.target.value : v)))}
                />
              </Field>
            ))}
            {template && (
              <div>
                <p className="mb-1 text-sm font-medium">Preview</p>
                <p className="rounded-md bg-muted p-3 text-sm whitespace-pre-wrap">{fillTemplate(template.body, variables)}</p>
              </div>
            )}
            <Button type="submit" disabled={!template || busy || variables.some((v) => !v.trim())}>Send template</Button>
          </form>
        );
      }}
    </Await>
  );
}
