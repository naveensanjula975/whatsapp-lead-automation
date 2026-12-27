"use client";

import { useState } from "react";

import type { OutgoingContent } from "@/components/inbox/composer";
import { Button } from "@/components/ui/button";
import { Field, Input, Textarea } from "@/components/ui/form";
import { Dialog } from "@/components/ui/overlay";

/** WhatsApp shows up to three choices as buttons. Four to ten need a list. */
export function choicesContent(text: string, options: string[]): OutgoingContent {
  const choices = options.map((title, index) => ({ id: `choice_${index + 1}`, title }));
  if (choices.length <= 3) return { kind: "buttons", text, buttons: choices };
  return { kind: "list", text, button: "See choices", rows: choices };
}

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onSend: (content: OutgoingContent) => void;
  busy: boolean;
}

export function ChoicesDialog({ open, onOpenChange, onSend, busy }: Props) {
  const [text, setText] = useState("");
  const [lines, setLines] = useState("");
  const options = lines.split("\n").map((line) => line.trim()).filter(Boolean);
  const limit = options.length > 3 ? 24 : 20;
  const tooLong = options.find((option) => option.length > limit);
  const error =
    options.length > 10 ? "WhatsApp allows up to 10 choices"
    : new Set(options).size !== options.length ? "Each choice must be different"
    : tooLong ? `“${tooLong}” is longer than ${limit} characters`
    : undefined;

  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Ask with choices" description="The customer taps an answer instead of typing it.">
      <form
        className="space-y-4"
        onSubmit={(event) => {
          event.preventDefault();
          onSend(choicesContent(text.trim(), options));
        }}
      >
        <Field label="Question">
          <Textarea value={text} maxLength={1024} required onChange={(event) => setText(event.target.value)} />
        </Field>
        <Field label="Choices" hint="One on each line. Up to three appear as buttons, and more appear as a list." error={error}>
          <Textarea value={lines} required onChange={(event) => setLines(event.target.value)} />
        </Field>
        {options.length > 0 && !error && (
          <Field label="Customer sees">
            <Input readOnly value={options.join(", ")} />
          </Field>
        )}
        <Button type="submit" disabled={busy || !text.trim() || !options.length || Boolean(error)}>Send question</Button>
      </form>
    </Dialog>
  );
}
