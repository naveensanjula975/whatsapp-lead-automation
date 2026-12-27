"use client";

import { Bell, Check, ChevronsUpDown, Plus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";

import { Button } from "@/components/ui/button";
import { Menu, MenuContent, MenuItem, MenuTrigger } from "@/components/ui/overlay";
import { useLive } from "@/lib/data";
import { label } from "@/lib/format";
import { useBusiness, useSession } from "@/lib/session";
import type { Notification } from "@/lib/types";

export function BusinessSwitcher() {
  const { session, selectBusiness } = useSession();
  const business = useBusiness();
  const router = useRouter();
  return (
    <Menu>
      <MenuTrigger asChild>
        <Button variant="ghost" className="w-full justify-between px-2" aria-label={`Business: ${business.name}. Switch`}>
          <span className="min-w-0 text-left">
            <span className="block truncate font-semibold">{business.name}</span>
            <span className="block text-xs font-normal text-muted-foreground">{label(business.role)}</span>
          </span>
          <ChevronsUpDown />
        </Button>
      </MenuTrigger>
      <MenuContent align="start">
        {session?.businesses.map((item) => (
          <MenuItem
            key={item.id}
            onSelect={() => {
              selectBusiness(item.id);
              // The open record belongs to the previous business.
              router.push("/app");
            }}
          >
            <Check className={item.id === business.id ? "" : "invisible"} /> {item.name}
          </MenuItem>
        ))}
        <MenuItem asChild>
          <Link href="/onboarding">
            <Plus /> Create a business
          </Link>
        </MenuItem>
      </MenuContent>
    </Menu>
  );
}

/** The latest notifications for the signed-in person and for the whole team. */
export function useNotifications(count = 30) {
  const uid = useSession().user?.uid ?? "";
  const live = useLive<Notification>("notifications", {
    where: [["recipient", "in", ["team", uid]]], orderBy: "created_at", limit: count, enabled: Boolean(uid),
  });
  return { ...live, uid, unread: live.items?.filter((n) => !n.read_by.includes(uid)).length ?? 0 };
}

export function NotificationBell() {
  const { unread } = useNotifications();
  const text = unread ? `Notifications, ${unread} unread` : "Notifications";
  return (
    <Button asChild variant="ghost" size="icon" className="relative">
      <Link href="/app/notifications" aria-label={text}>
        <Bell />
        {unread > 0 && (
          <span aria-hidden className="absolute top-1 right-1 min-w-4 rounded-full bg-person px-1 text-center text-[0.65rem] font-semibold text-[#2b1c00]">
            {unread > 29 ? "30+" : unread}
          </span>
        )}
      </Link>
    </Button>
  );
}
