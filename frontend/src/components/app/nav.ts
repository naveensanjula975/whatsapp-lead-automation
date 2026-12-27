import {
  Activity, BarChart3, BookOpen, Bot, Building2, CreditCard, FileText, LayoutDashboard, ListChecks, Megaphone,
  MessageSquare, Package, Plug, ScrollText, Settings, ShoppingBag, Target, Users, UsersRound, Workflow,
  type LucideIcon,
} from "lucide-react";

import type { Permission } from "@/lib/types";

export interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  permission?: Permission;
}

export interface NavGroup {
  label?: string;
  items: NavItem[];
}

export const BUSINESS_NAV: NavGroup[] = [
  { items: [{ href: "/app", label: "Overview", icon: LayoutDashboard }] },
  {
    label: "Customers",
    items: [
      { href: "/app/conversations", label: "Conversations", icon: MessageSquare, permission: "conversations:read" },
      { href: "/app/leads", label: "Leads", icon: Target, permission: "leads:read" },
      { href: "/app/customers", label: "Customers", icon: Users, permission: "customers:read" },
    ],
  },
  {
    label: "Sales",
    items: [
      { href: "/app/products", label: "Products", icon: Package, permission: "catalog:read" },
      { href: "/app/orders", label: "Orders", icon: ShoppingBag, permission: "catalog:read" },
      { href: "/app/campaigns", label: "Campaigns", icon: Megaphone, permission: "analytics:read" },
      { href: "/app/analytics", label: "Analytics", icon: BarChart3, permission: "analytics:read" },
    ],
  },
  {
    label: "Automation",
    items: [
      { href: "/app/automations", label: "Automations", icon: Workflow, permission: "automations:manage" },
      { href: "/app/knowledge", label: "Knowledge base", icon: BookOpen, permission: "knowledge:manage" },
      { href: "/app/templates", label: "Message templates", icon: FileText, permission: "conversations:read" },
      { href: "/app/ai-settings", label: "AI settings", icon: Bot, permission: "business:manage" },
    ],
  },
  {
    label: "Business",
    items: [
      { href: "/app/team", label: "Team members", icon: UsersRound, permission: "team:manage" },
      { href: "/app/integrations", label: "Integrations", icon: Plug, permission: "integrations:manage" },
      { href: "/app/settings", label: "Business settings", icon: Settings, permission: "business:manage" },
      { href: "/app/billing", label: "Billing", icon: CreditCard, permission: "billing:manage" },
    ],
  },
];

export const ADMIN_NAV: NavGroup[] = [
  {
    items: [
      { href: "/admin", label: "Platform overview", icon: LayoutDashboard },
      { href: "/admin/businesses", label: "Businesses", icon: Building2 },
      { href: "/admin/users", label: "Users", icon: Users },
      { href: "/admin/subscriptions", label: "Subscriptions", icon: CreditCard },
      { href: "/admin/analytics", label: "Platform analytics", icon: BarChart3 },
      { href: "/admin/health", label: "Integration health", icon: Activity },
      { href: "/admin/logs", label: "System logs", icon: ScrollText },
      { href: "/admin/failed-tasks", label: "Failed tasks", icon: ListChecks },
    ],
  },
];
