"use client";

import type { ReactNode } from "react";

import { BusinessSwitcher, NotificationBell } from "@/components/app/business-tools";
import { GlobalSearch } from "@/components/app/global-search";
import { Guard } from "@/components/app/guard";
import { BUSINESS_NAV } from "@/components/app/nav";
import { Shell } from "@/components/app/shell";
import { SimulatedBadge } from "@/components/ui/display";
import { useBusiness } from "@/lib/session";

function BusinessShell({ children }: { children: ReactNode }) {
  const { id, can, is_demo } = useBusiness();
  const groups = BUSINESS_NAV.map((group) => ({
    ...group, items: group.items.filter((item) => !item.permission || can(item.permission)),
  })).filter((group) => group.items.length > 0);

  return (
    <Shell
      groups={groups}
      title={<BusinessSwitcher />}
      tools={
        <>
          <GlobalSearch />
          {is_demo && <SimulatedBadge>Demo data</SimulatedBadge>}
          <span className="flex-1" />
          <NotificationBell />
        </>
      }
    >
      {/* The key resets page state, so nothing typed for one business carries over to another. */}
      <div key={id}>{children}</div>
    </Shell>
  );
}

export default function AppLayout({ children }: { children: ReactNode }) {
  return (
    <Guard needs="business">
      <BusinessShell>{children}</BusinessShell>
    </Guard>
  );
}
