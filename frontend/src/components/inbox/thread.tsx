"use client";

import { ArrowLeft, CheckCircle2, PanelRight, RotateCcw } from "lucide-react";
import Link from "next/link";
import { useEffect, useLayoutEffect, useRef, useState } from "react";

import { Composer } from "@/components/inbox/composer";
import { MODES } from "@/components/inbox/conversation-list";
import { MessageBubble } from "@/components/inbox/message-bubble";
import { Button } from "@/components/ui/button";
import { Badge, ErrorState, Loading, SimulatedBadge } from "@/components/ui/display";
import { Switch } from "@/components/ui/form";
import { useBusinessProfile, useLive, useMembers, useTenantChange } from "@/lib/data";
import { useBusiness } from "@/lib/session";
import type { Conversation, Message } from "@/lib/types";
import { cn } from "@/lib/utils";

export function Thread({ conversation, onShowDetails }: { conversation: Conversation; onShowDetails: () => void }) {
  const { can } = useBusiness();
  const timezone = useBusinessProfile().data?.timezone;
  const members = useMembers().data;
  const [count, setCount] = useState(50);
  const live = useLive<Message>("messages", {
    where: [["conversation_id", "==", conversation.id]], orderBy: "created_at", limit: count,
  });
  const messages = live.items?.toReversed();
  const newest = live.items?.[0]?.id;
  const bottom = useRef<HTMLDivElement>(null);
  const canReply = can("conversations:reply");

  // Follow the conversation when a message arrives, but stay in place when loading earlier ones.
  useLayoutEffect(() => {
    if (newest) bottom.current?.scrollIntoView({ block: "end" });
  }, [newest]);

  const { mutate: markRead } = useTenantChange();
  const unread = conversation.unread_count > 0;
  useEffect(() => {
    if (unread && canReply) markRead({ path: `/conversations/${conversation.id}/read`, method: "POST" });
  }, [unread, canReply, conversation.id, markRead]);

  return (
    <section aria-label={`Conversation with ${conversation.customer_name || "customer"}`} className="flex h-full min-w-0 flex-col">
      <div className="flex items-center gap-2 px-3 py-2">
        <Button asChild variant="ghost" size="icon" className="lg:hidden">
          <Link href="/app/conversations" aria-label="Back to conversations"><ArrowLeft /></Link>
        </Button>
        <div className="min-w-0 flex-1">
          <h2 className="truncate font-semibold">{conversation.customer_name || "Unknown customer"}</h2>
          <p className="truncate text-sm text-muted-foreground">{conversation.customer_phone ?? "Phone number not shared"}</p>
        </div>
        {(conversation.is_synthetic || messages?.some((m) => m.is_simulated)) && <SimulatedBadge />}
        {conversation.status === "resolved" && <Badge tone="success">Resolved</Badge>}
        {canReply && <ResolveButton conversation={conversation} />}
        <Button variant="ghost" size="icon" className="xl:hidden" onClick={onShowDetails} aria-label="Customer details">
          <PanelRight />
        </Button>
      </div>
      <ControlBar conversation={conversation} canReply={canReply} />

      <div className="flex-1 overflow-y-auto p-4">
        {live.error ? (
          <ErrorState error={live.error} />
        ) : !messages ? (
          <Loading />
        ) : (
          <>
            {messages.length === count && (
              <div className="mb-4 text-center">
                <Button variant="outline" size="sm" onClick={() => setCount(count + 50)}>Load earlier messages</Button>
              </div>
            )}
            <ol className="space-y-4" aria-label="Messages" aria-live="polite">
              {messages.map((message) => (
                <MessageBubble key={message.id} message={message} members={members} timezone={timezone} />
              ))}
            </ol>
          </>
        )}
        <div ref={bottom} />
      </div>
      {canReply && conversation.mode !== "ai" && <Composer key={conversation.id} conversation={conversation} />}
    </section>
  );
}

function ResolveButton({ conversation }: { conversation: Conversation }) {
  const resolved = conversation.status === "resolved";
  const change = useTenantChange({ success: resolved ? "Conversation reopened" : "Conversation resolved" });
  return (
    <Button
      variant="outline" size="sm" disabled={change.isPending}
      onClick={() =>
        change.mutate({
          path: `/conversations/${conversation.id}`, method: "PATCH", body: { status: resolved ? "open" : "resolved" },
        })
      }
    >
      {resolved ? <RotateCcw /> : <CheckCircle2 />}
      {resolved ? "Reopen" : "Resolve"}
    </Button>
  );
}

/** States who is answering, and changes it. */
export function ControlBar({ conversation, canReply }: { conversation: Conversation; canReply: boolean }) {
  const change = useTenantChange();
  const { mode } = conversation;
  const { icon: Icon, text } = MODES[mode];
  const setMode = (next: Conversation["mode"]) =>
    change.mutate({ path: `/conversations/${conversation.id}`, method: "PATCH", body: { mode: next } });

  return (
    <div
      className={cn(
        "flex flex-wrap items-center gap-x-4 gap-y-2 border-b-4 px-4 py-2.5",
        mode === "ai" ? "border-ai bg-ai-soft" : "border-person bg-person-soft",
      )}
    >
      <p role="status" className="flex flex-1 items-center gap-2 text-sm font-semibold whitespace-nowrap">
        <Icon aria-hidden className="size-4" />
        {conversation.needs_human && mode !== "ai" ? "This customer needs a person" : text}
      </p>
      {canReply && mode !== "ai" && (
        <label className="flex items-center gap-2 text-sm">
          <Switch
            checked={mode === "assisted"} disabled={change.isPending}
            onCheckedChange={(checked) => setMode(checked ? "assisted" : "human")}
          />
          AI drafts
        </label>
      )}
      {canReply && (
        <Button
          variant={mode === "ai" ? "person" : "outline"} size="sm" disabled={change.isPending}
          onClick={() => setMode(mode === "ai" ? "human" : "ai")}
        >
          {mode === "ai" ? "Take over" : "Resume AI"}
        </Button>
      )}
    </div>
  );
}
