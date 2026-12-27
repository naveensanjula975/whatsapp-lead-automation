"use client";

import { Bot, Inbox, PencilLine, UserRound } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Badge, Empty, ErrorState, Loading } from "@/components/ui/display";
import { Input, Select } from "@/components/ui/form";
import { useBusinessProfile, useLive, useTenant } from "@/lib/data";
import { shortTime } from "@/lib/format";
import { useDebounced } from "@/lib/hooks";
import { useSession } from "@/lib/session";
import type { Conversation, Mode, Page } from "@/lib/types";
import { cn } from "@/lib/utils";

type FilterId = "open" | "needs_human" | "mine" | "ai" | "assisted" | "human" | "resolved";

const FILTERS: Record<FilterId, string> = {
  open: "All open", needs_human: "Needs a person", mine: "Assigned to me", ai: "AI is answering",
  assisted: "AI drafts, person sends", human: "Person is answering", resolved: "Resolved",
};

type Condition = [string, "==", string | boolean];

function conditions(filter: FilterId, uid: string): Condition[] {
  if (filter === "open" || filter === "resolved") return [["status", "==", filter]];
  if (filter === "needs_human") return [["needs_human", "==", true]];
  if (filter === "mine") return [["assigned_to", "==", uid]];
  return [["mode", "==", filter]];
}

export const MODES: Record<Mode, { icon: typeof Bot; text: string }> = {
  ai: { icon: Bot, text: "AI is answering" },
  assisted: { icon: PencilLine, text: "Person is answering with AI drafts" },
  human: { icon: UserRound, text: "Person is answering" },
};

export function ConversationList({ selected }: { selected: string | null }) {
  const uid = useSession().user?.uid ?? "";
  const timezone = useBusinessProfile().data?.timezone;
  const [filter, setFilter] = useState<FilterId>("open");
  const [text, setText] = useState("");
  const [count, setCount] = useState(50);
  const search = useDebounced(text.trim());
  const searching = search.length >= 2;

  const live = useLive<Conversation>("conversations", {
    where: conditions(filter, uid), orderBy: "last_message_at", limit: count, enabled: !searching,
  });
  // Search goes through the API, which normalises the text the same way the index does.
  const found = useTenant<Page<Conversation>>("/conversations", { search, limit: 50 }, { enabled: searching });
  const items = searching ? found.data?.items : live.items;
  const error = searching ? found.error : live.error;

  return (
    <div className="flex h-full flex-col">
      <div className="space-y-2 border-b p-3">
        <h1 className="sr-only">Conversations</h1>
        <Input type="search" aria-label="Search conversations" placeholder="Name or phone number" value={text} onChange={(e) => setText(e.target.value)} />
        <Select
          aria-label="Show" value={filter} disabled={searching}
          onChange={(event) => {
            setFilter(event.target.value as FilterId);
            setCount(50);
          }}
        >
          {Object.entries(FILTERS).map(([value, name]) => (
            <option key={value} value={value}>{name}</option>
          ))}
        </Select>
      </div>
      <div className="flex-1 overflow-y-auto">
        {error ? (
          <div className="p-3"><ErrorState error={error} /></div>
        ) : !items ? (
          <div className="p-3"><Loading /></div>
        ) : !items.length ? (
          <div className="p-3">
            <Empty icon={Inbox} title={searching ? "No matches" : "No conversations here"}>
              {searching ? "Try the start of a name, or a full phone number." : "New WhatsApp messages appear here as they arrive."}
            </Empty>
          </div>
        ) : (
          <>
            <ul className="divide-y">
              {items.map((item) => (
                <Row key={item.id} item={item} active={item.id === selected} timezone={timezone} />
              ))}
            </ul>
            {!searching && items.length === count && (
              <div className="p-3 text-center">
                <Button variant="outline" size="sm" onClick={() => setCount(count + 50)}>Load more</Button>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}

function Row({ item, active, timezone }: { item: Conversation; active: boolean; timezone?: string }) {
  const mode = MODES[item.mode];
  const unread = item.unread_count > 0;
  return (
    <li>
      <Link
        href={`/app/conversations?id=${item.id}`} aria-current={active ? "true" : undefined}
        className={cn(
          // The edge shows who is in control, as in the open conversation.
          "block border-l-4 px-4 py-3 hover:bg-muted",
          item.mode === "ai" ? "border-l-ai" : "border-l-person",
          active && "bg-muted",
        )}
      >
        <span className="flex items-baseline justify-between gap-2">
          <span className={cn("truncate text-sm", unread ? "font-bold" : "font-medium")}>
            {item.customer_name || item.customer_phone || "Unknown customer"}
          </span>
          <time dateTime={item.last_message_at} className="shrink-0 text-xs text-muted-foreground">
            {shortTime(item.last_message_at, timezone)}
          </time>
        </span>
        <span className="mt-0.5 flex items-center gap-2">
          <mode.icon aria-hidden className="size-3.5 shrink-0 text-muted-foreground" />
          <span className="sr-only">{mode.text}.</span>
          <span className={cn("min-w-0 flex-1 truncate text-sm", unread ? "text-foreground" : "text-muted-foreground")}>
            {item.last_message_text || "Attachment"}
          </span>
          {unread && (
            <Badge tone="ai">
              {item.unread_count}
              <span className="sr-only"> unread</span>
            </Badge>
          )}
        </span>
        {item.needs_human && <Badge tone="person" className="mt-1.5">Needs a person</Badge>}
      </Link>
    </li>
  );
}
