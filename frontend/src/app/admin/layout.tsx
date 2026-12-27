"use client";

import Link from "next/link";
import type { ReactNode } from "react";

import { Guard } from "@/components/app/guard";
import { ADMIN_NAV } from "@/components/app/nav";
import { Shell } from "@/components/app/shell";
import { Button } from "@/components/ui/button";
import { useSession } from "@/lib/session";

export default function AdminLayout({ children }: { children: ReactNode }) {
  const { session } = useSession();
  return (
    <Guard needs="super_admin">
      <Shell
        groups={ADMIN_NAV}
        title={<span className="font-semibold">Platform admin</span>}
        tools={!!session?.businesses.length && <Button asChild variant="outline" size="sm"><Link href="/app">Open business dashboard</Link></Button>}
      >
        {children}
      </Shell>
    </Guard>
  );
}
