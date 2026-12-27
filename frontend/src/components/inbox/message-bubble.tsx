"use client";

import { useMutation } from "@tanstack/react-query";
import { AlertCircle, Check, CheckCheck, Clock, Paperclip } from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { memberName } from "@/lib/data";
import { time } from "@/lib/format";
import { useBusiness } from "@/lib/session";
import type { Member, Message, MessageStatus } from "@/lib/types";
import { cn } from "@/lib/utils";

const STATUS: Record<MessageStatus, { icon: typeof Check; text: string } | null> = {
  received: null,
  queued: { icon: Clock, text: "Waiting to send" },
  sending: { icon: Clock, text: "Sending" },
  sent: { icon: Check, text: "Sent" },
  delivered: { icon: CheckCheck, text: "Delivered" },
  read: { icon: CheckCheck, text: "Read" },
  failed: { icon: AlertCircle, text: "Not sent" },
};

/** Common failures in plain words. Anything else shows its code, for support. */
const ERRORS: Record<string, string> = {
  messaging_window_closed: "The 24-hour window had closed. Send an approved template instead.",
  customer_opted_out: "This customer opted out of messages.",
  template_not_approved: "Meta has not approved this template.",
  marketing_opt_in_required: "The customer has not opted in to marketing messages.",
  human_controlled: "A person took over before this automated message was sent.",
  unknown_send_outcome: "WhatsApp did not confirm this message. Check with the customer before sending it again.",
  retries_exhausted: "WhatsApp could not be reached after several tries.",
};

export function MessageBubble({ message, members, timezone }: { message: Message; members?: Member[]; timezone?: string }) {
  const incoming = message.direction === "in";
  const automated = ["ai", "automation", "system"].includes(message.sender);
  const sender = {
    customer: "Customer", ai: "AI", automation: "Automation", system: "System",
    agent: memberName(members, message.sender_id),
  }[message.sender];
  const status = STATUS[message.status];
  return (
    <li className={cn("max-w-[85%] md:max-w-[70%]", !incoming && "ml-auto")}>
      <div
        className={cn(
          "rounded-lg px-3.5 py-2.5",
          incoming && "bg-muted",
          !incoming && automated && "border-r-4 border-ai bg-ai-soft",
          !incoming && !automated && "border-r-4 border-person bg-person-soft",
          message.status === "failed" && "border border-danger",
        )}
      >
        {/* Customer text is untrusted. React escapes it, and it is never treated as HTML. */}
        {message.text && <p className="text-sm break-words whitespace-pre-wrap">{message.text}</p>}
        {message.attachment && <AttachmentButton message={message} />}
        {message.content?.url && (
          <a href={message.content.url} target="_blank" rel="noopener noreferrer" className="flex items-center gap-1.5 text-sm underline">
            <Paperclip aria-hidden className="size-4" /> {message.content.filename ?? `Open ${message.content.kind}`}
          </a>
        )}
      </div>
      <p className={cn("mt-1 flex items-center gap-1.5 text-xs text-muted-foreground", !incoming && "justify-end")}>
        {sender}, <time dateTime={message.created_at}>{time(message.created_at, timezone)}</time>
        {status && !incoming && (
          <span className={cn("inline-flex items-center gap-1", message.status === "read" && "text-ai", message.status === "failed" && "text-danger")}>
            <status.icon aria-hidden className="size-3.5" /> {status.text}
          </span>
        )}
      </p>
      {message.status === "failed" && (
        <p className="text-right text-xs text-danger">
          {ERRORS[message.error_code ?? ""] ?? `Error code: ${message.error_code ?? "unknown"}`}
        </p>
      )}
    </li>
  );
}

function AttachmentButton({ message }: { message: Message }) {
  const { base } = useBusiness();
  const path = `${base}/conversations/${message.conversation_id}/messages/${message.id}/attachment`;
  const open = useMutation({
    mutationFn: async (tab: Window | null) => ({ tab, url: (await api<{ url: string }>(path)).url }),
    onSuccess: ({ tab, url }) => {
      if (tab) tab.location.href = url;
      else toast.error("Your browser blocked the new tab. Allow pop-ups for this site.");
    },
    onError: (error, tab) => {
      tab?.close();
      toast.error(error.message);
    },
  });
  return (
    <Button
      variant="link" disabled={open.isPending}
      onClick={() => {
        // The tab must open inside the click, before the link has been fetched.
        const tab = window.open("", "_blank");
        if (tab) tab.opener = null;
        open.mutate(tab);
      }}
    >
      <Paperclip /> {message.attachment?.filename ?? `Open ${message.kind}`}
    </Button>
  );
}
