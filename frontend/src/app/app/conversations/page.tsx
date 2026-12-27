"use client";

import { MessageSquare } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useState } from "react";

import { ConversationList } from "@/components/inbox/conversation-list";
import { CustomerPanel } from "@/components/inbox/customer-panel";
import { Thread } from "@/components/inbox/thread";
import { Empty, ErrorState, Loading } from "@/components/ui/display";
import { Dialog } from "@/components/ui/overlay";
import { useLiveDocument } from "@/lib/data";
import type { Conversation } from "@/lib/types";
import { cn } from "@/lib/utils";

export default function ConversationsPage() {
  const id = useSearchParams().get("id");
  return (
    // Fills the area below the top bar. Each column scrolls on its own.
    <div className="-m-4 flex h-[calc(100dvh-4rem)] bg-surface md:-m-6">
      <div className={cn("w-full shrink-0 border-r lg:block lg:w-80", id && "hidden")}>
        <ConversationList selected={id} />
      </div>
      <div className={cn("min-w-0 flex-1", !id && "hidden lg:block")}>
        {id ? (
          <OpenConversation key={id} id={id} />
        ) : (
          <div className="grid h-full place-items-center p-6">
            <Empty icon={MessageSquare} title="Choose a conversation">Messages, notes and the customer&apos;s details open here.</Empty>
          </div>
        )}
      </div>
    </div>
  );
}

function OpenConversation({ id }: { id: string }) {
  const [details, setDetails] = useState(false);
  const { item, error } = useLiveDocument<Conversation>("conversations", id);
  if (error) return <div className="p-6"><ErrorState error={error} /></div>;
  if (item === undefined) return <div className="p-6"><Loading /></div>;
  if (item === null) return <div className="p-6"><Empty title="This conversation no longer exists" /></div>;
  return (
    <div className="flex h-full">
      <div className="min-w-0 flex-1">
        <Thread conversation={item} onShowDetails={() => setDetails(true)} />
      </div>
      <aside aria-label="Customer details" className="hidden w-80 shrink-0 overflow-y-auto border-l p-4 xl:block">
        <CustomerPanel conversation={item} />
      </aside>
      <Dialog open={details} onOpenChange={setDetails} title="Customer details" variant="side">
        <CustomerPanel conversation={item} />
      </Dialog>
    </div>
  );
}
