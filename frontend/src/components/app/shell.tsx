"use client";

import { LogOut, Menu as MenuIcon, PanelLeftClose, PanelLeftOpen, ShieldCheck, UserRound } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState, type ReactNode } from "react";

import type { NavGroup } from "@/components/app/nav";
import { ThemeToggle } from "@/components/app/theme-toggle";
import { Button } from "@/components/ui/button";
import { Dialog, Menu, MenuContent, MenuItem, MenuTrigger } from "@/components/ui/overlay";
import { useSession } from "@/lib/session";
import { cn } from "@/lib/utils";

const COLLAPSED_KEY = "leadflow.sidebar";

function NavLinks({ groups, collapsed, onNavigate }: { groups: NavGroup[]; collapsed?: boolean; onNavigate?: () => void }) {
  const pathname = usePathname();
  const root = groups[0]?.items[0]?.href;
  return (
    <nav aria-label="Main" className="space-y-5">
      {groups.map((group, index) => (
        <div key={group.label ?? index}>
          {group.label && !collapsed && <p className="mb-1 px-3 text-xs text-muted-foreground">{group.label}</p>}
          <ul className="space-y-0.5">
            {group.items.map(({ href, label, icon: Icon }) => {
              const active = pathname === href || (href !== root && pathname.startsWith(`${href}/`));
              return (
                <li key={href}>
                  <Link
                    href={href} onClick={onNavigate} aria-current={active ? "page" : undefined}
                    title={collapsed ? label : undefined}
                    className={cn(
                      "flex min-h-9 items-center gap-3 rounded-md px-3 py-1.5 text-sm hover:bg-muted",
                      active && "bg-muted font-semibold",
                      collapsed && "justify-center px-0",
                    )}
                  >
                    <Icon aria-hidden className="size-4 shrink-0" />
                    <span className={cn(collapsed && "sr-only")}>{label}</span>
                  </Link>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </nav>
  );
}

interface ShellProps {
  groups: NavGroup[];
  /** Shown at the top of the sidebar. */
  title: ReactNode;
  /** Extra controls for the top bar. */
  tools?: ReactNode;
  children: ReactNode;
}

export function Shell({ groups, title, tools, children }: ShellProps) {
  // The shell renders only after sign-in, in the browser, so storage is available here.
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem(COLLAPSED_KEY) === "1");
  const [open, setOpen] = useState(false);
  const { session, signOut } = useSession();

  function toggle() {
    localStorage.setItem(COLLAPSED_KEY, collapsed ? "0" : "1");
    setCollapsed(!collapsed);
  }

  return (
    <div className="flex min-h-dvh">
      <a
        href="#content"
        className="sr-only z-50 rounded-md bg-primary px-4 py-2 text-primary-foreground focus:not-sr-only focus:fixed focus:top-2 focus:left-2"
      >
        Skip to content
      </a>
      <aside
        className={cn(
          "sticky top-0 hidden h-dvh shrink-0 flex-col border-r bg-surface lg:flex",
          collapsed ? "w-16" : "w-60",
        )}
      >
        <div className={cn("flex h-16 items-center border-b px-3", collapsed && "justify-center")}>
          {!collapsed && <div className="min-w-0 flex-1">{title}</div>}
          <Button
            variant="ghost" size="icon" onClick={toggle} aria-expanded={!collapsed}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            {collapsed ? <PanelLeftOpen /> : <PanelLeftClose />}
          </Button>
        </div>
        <div className="flex-1 overflow-y-auto p-3">
          <NavLinks groups={groups} collapsed={collapsed} />
        </div>
      </aside>

      <Dialog open={open} onOpenChange={setOpen} title="Menu" variant="nav">
        <div className="mb-4">{title}</div>
        <NavLinks groups={groups} onNavigate={() => setOpen(false)} />
      </Dialog>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-16 items-center gap-2 border-b bg-surface px-4">
          <Button variant="ghost" size="icon" className="lg:hidden" onClick={() => setOpen(true)} aria-label="Open menu">
            <MenuIcon />
          </Button>
          <div className="flex min-w-0 flex-1 items-center gap-2">{tools}</div>
          <ThemeToggle />
          <Menu>
            <MenuTrigger asChild>
              <Button variant="ghost" size="icon" aria-label="Your account">
                <UserRound />
              </Button>
            </MenuTrigger>
            <MenuContent>
              <p className="max-w-64 truncate px-3 py-2 text-sm text-muted-foreground">{session?.user.email}</p>
              {/* The profile page belongs to the business dashboard. */}
              {!!session?.businesses.length && (
                <MenuItem asChild>
                  <Link href="/app/profile">
                    <UserRound /> Profile
                  </Link>
                </MenuItem>
              )}
              {session?.is_super_admin && (
                <MenuItem asChild>
                  <Link href="/admin">
                    <ShieldCheck /> Platform admin
                  </Link>
                </MenuItem>
              )}
              <MenuItem onSelect={() => void signOut()}>
                <LogOut /> Sign out
              </MenuItem>
            </MenuContent>
          </Menu>
        </header>
        <main id="content" tabIndex={-1} className="min-w-0 flex-1 p-4 outline-none md:p-6">
          {children}
        </main>
      </div>
    </div>
  );
}
