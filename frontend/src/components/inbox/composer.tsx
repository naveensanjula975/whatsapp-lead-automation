"use client";

import { FileText, ListPlus, MessageSquareQuote, Paperclip, Send, Sparkles } from "lucide-react";
import { useRef, useState } from "react";
import { toast } from "sonner";

import { ChoicesDialog } from "@/components/inbox/choices-dialog";
import { TemplateDialog } from "@/components/inbox/template-dialog";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/form";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@/components/ui/overlay";
import { useBusinessProfile, useTenantChange } from "@/lib/data";
import { windowRemaining } from "@/lib/format";
import { useNow } from "@/lib/hooks";
import type { Conversation, Message } from "@/lib/types";

export type OutgoingContent =
  | { kind: "text"; text: string }
  | { kind: "image" | "document" | "video"; url: string; caption: string | null; filename: string | null }
  | { kind: "buttons"; text: string; buttons: { id: string; title: string }[] }
  | { kind: "list"; text: string; button: string; rows: { id: string; title: string }[] }
  | { kind: "template"; template_id: string; variables: string[] };

interface Suggestion {
  reply: string;
  intent: string;
  confidence: number;
  warning: string | null;
}

export function Composer({ conversation }: { conversation: Conversation }) {
  const path = `/conversations/${conversation.id}`;
  const [text, setText] = useState("");
  // The server flags drafts with amounts or links that are not in the business's own data.
  const [unverified, setUnverified] = useState(false);
  const [dialog, setDialog] = useState<"template" | "choices" | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  // Kept until the message is accepted, so trying again after a lost reply cannot send it twice.
  const key = useRef<{ content: string; value: string } | null>(null);
  const quickReplies = useBusinessProfile().data?.messaging.quick_replies ?? [];
  const now = useNow();

  const send = useTenantChange<Message>();
  const upload = useTenantChange<{ kind: "image" | "document" | "video"; url: string }>();
  const suggest = useTenantChange<Suggestion>({
    onSuccess: (suggestion) => {
      setText(suggestion.reply);
      setUnverified(Boolean(suggestion.warning));
    },
  });
  const busy = send.isPending || upload.isPending;

  function submit(content: OutgoingContent, done: () => void) {
    const serialised = JSON.stringify(content);
    if (key.current?.content !== serialised) key.current = { content: serialised, value: crypto.randomUUID() };
    send.mutate(
      { path: `${path}/messages`, method: "POST", body: { content, idempotency_key: key.current.value } },
      {
        onSuccess: () => {
          key.current = null;
          done();
        },
      },
    );
  }

  function sendText() {
    const message = text.trim();
    if (!message || busy) return;
    submit({ kind: "text", text: message }, () => {
      setText("");
      setUnverified(false);
    });
  }

  function sendFile(file: File) {
    if (file.size > 10 * 1024 * 1024) {
      toast.error("Choose a file smaller than 10 MB");
      return;
    }
    const body = new FormData();
    body.append("file", file);
    upload.mutate(
      { path: `${path}/uploads`, method: "POST", body },
      {
        onSuccess: ({ kind, url }) =>
          submit(
            { kind, url, caption: text.trim() || null, filename: kind === "document" ? file.name : null },
            () => setText(""),
          ),
      },
    );
  }

  const remaining = windowRemaining(conversation.last_inbound_at, now);
  const open = remaining > 2 * 60_000; // The server stops two minutes early too.
  const dialogs = (
    <>
      <TemplateDialog
        open={dialog === "template"} onOpenChange={(value) => setDialog(value ? "template" : null)} busy={busy}
        onSend={(content) => submit(content, () => setDialog(null))}
      />
      <ChoicesDialog
        open={dialog === "choices"} onOpenChange={(value) => setDialog(value ? "choices" : null)} busy={busy}
        onSend={(content) => submit(content, () => setDialog(null))}
      />
    </>
  );

  if (!open) {
    return (
      <div className="flex flex-wrap items-center justify-between gap-3 border-t p-4">
        <p className="max-w-prose text-sm">
          The customer last wrote more than 24 hours ago, so WhatsApp accepts only approved templates.
        </p>
        <Button onClick={() => setDialog("template")}><FileText /> Choose template</Button>
        {dialogs}
      </div>
    );
  }

  const hours = Math.floor(remaining / 3_600_000);
  return (
    <div className="border-t p-3">
      {unverified && (
        <p role="status" className="mb-2 rounded-md bg-person-soft p-2 text-sm text-person-ink">
          Check this draft before sending. It contains an amount or link that is not in your products or knowledge base.
        </p>
      )}
      <Textarea
        aria-label="Reply" className="min-h-20 resize-y" maxLength={4096} value={text}
        placeholder="Write a reply. Press Enter to send, or Shift and Enter for a new line."
        onChange={(event) => setText(event.target.value)}
        onKeyDown={(event) => {
          // Sinhala and Tamil keyboards use Enter to finish composing a word.
          if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
            event.preventDefault();
            sendText();
          }
        }}
      />
      <div className="mt-2 flex flex-wrap items-center gap-1">
        <input
          ref={fileInput} type="file" className="hidden" accept="image/jpeg,image/png,application/pdf,video/mp4"
          onChange={(event) => {
            const file = event.target.files?.[0];
            if (file) sendFile(file);
            event.target.value = "";
          }}
        />
        <Button variant="ghost" size="icon" aria-label="Attach a file" title="Attach a file" disabled={busy} onClick={() => fileInput.current?.click()}>
          <Paperclip />
        </Button>
        <Menu>
          <MenuTrigger asChild>
            <Button variant="ghost" size="icon" aria-label="Quick replies" title="Quick replies"><MessageSquareQuote /></Button>
          </MenuTrigger>
          <MenuContent align="start" className="max-h-72 max-w-80 overflow-y-auto">
            {quickReplies.length ? (
              quickReplies.map((reply) => (
                <MenuItem key={reply} onSelect={() => setText((current) => (current ? `${current}\n${reply}` : reply))}>
                  <span className="line-clamp-2">{reply}</span>
                </MenuItem>
              ))
            ) : (
              <p className="px-3 py-2 text-sm text-muted-foreground">Add quick replies in Business settings.</p>
            )}
          </MenuContent>
        </Menu>
        <Button variant="ghost" size="icon" aria-label="Ask with choices" title="Ask with choices" onClick={() => setDialog("choices")}>
          <ListPlus />
        </Button>
        <Button variant="ghost" size="icon" aria-label="Choose template" title="Choose template" onClick={() => setDialog("template")}>
          <FileText />
        </Button>
        <Button
          variant="ghost" size="sm" disabled={suggest.isPending}
          onClick={() => suggest.mutate({ path: `${path}/suggestions`, method: "POST" })}
        >
          <Sparkles /> {suggest.isPending ? "Drafting" : "Draft with AI"}
        </Button>
        <span className="flex-1" />
        <span className="text-xs text-muted-foreground">
          {hours ? `${hours} h left to reply freely` : "Less than 1 h left to reply freely"}
        </span>
        <Button onClick={sendText} disabled={busy || !text.trim()}><Send /> Send</Button>
      </div>
      {dialogs}
    </div>
  );
}
