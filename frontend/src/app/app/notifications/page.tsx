"use client";

import { Bell } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { useNotifications } from "@/components/app/business-tools";
import { Button } from "@/components/ui/button";
import { Badge, Empty, ErrorState, Loading, PageHeader } from "@/components/ui/display";
import { useBusinessProfile, useTenantChange } from "@/lib/data";
import { dateTime } from "@/lib/format";
import type { Notification } from "@/lib/types";

export default function NotificationsPage() {
  const [count, setCount] = useState(30);
  const { items, error, uid, unread } = useNotifications(count);
  const timezone = useBusinessProfile().data?.timezone;
  const read = useTenantChange();
  const markRead = (item: Notification) => {
    if (!item.read_by.includes(uid)) read.mutate({ path: `/notifications/${item.id}/read`, method: "POST" });
  };

  return (
    <>
      <PageHeader title="Notifications">
        {unread > 0 && (
          <Button variant="outline" disabled={read.isPending} onClick={() => items?.forEach(markRead)}>Mark all as read</Button>
        )}
      </PageHeader>
      {error ? (
        <ErrorState error={error} />
      ) : !items ? (
        <Loading />
      ) : !items.length ? (
        <Empty icon={Bell} title="No notifications yet">You are told here when a customer needs a person or an automation alerts the team.</Empty>
      ) : (
        <>
          <ul className="divide-y rounded-lg border bg-surface">
            {items.map((item) => {
              const isUnread = !item.read_by.includes(uid);
              const content = (
                <>
                  <span className={isUnread ? "font-semibold" : ""}>{item.title}</span>
                  {isUnread && <Badge tone="person">New</Badge>}
                  <span className="ml-auto text-sm text-muted-foreground">{dateTime(item.created_at, timezone)}</span>
                </>
              );
              const classes = "flex w-full flex-wrap items-center gap-x-3 gap-y-1 px-4 py-3 text-left hover:bg-muted";
              return (
                <li key={item.id}>
                  {/* Links are written by the server, but only paths inside the dashboard are followed. */}
                  {item.link?.startsWith("/app/") ? (
                    <Link href={item.link} className={classes} onClick={() => markRead(item)}>{content}</Link>
                  ) : (
                    <button type="button" className={classes} onClick={() => markRead(item)}>{content}</button>
                  )}
                </li>
              );
            })}
          </ul>
          {items.length === count && (
            <div className="mt-4 text-center"><Button variant="outline" onClick={() => setCount(count + 30)}>Load more</Button></div>
          )}
        </>
      )}
    </>
  );
}
