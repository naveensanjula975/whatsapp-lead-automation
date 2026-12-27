"use client";

import { ArrowLeft } from "lucide-react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useParams } from "next/navigation";

import { Await, Loading } from "@/components/ui/display";
import { useTenant } from "@/lib/data";
import type { Automation } from "@/lib/types";

// The canvas is large and works only in the browser.
const WorkflowBuilder = dynamic(() => import("@/components/workflow/builder").then((m) => m.WorkflowBuilder), {
  ssr: false, loading: () => <Loading />,
});

export default function AutomationPage() {
  const { id } = useParams<{ id: string }>();
  const query = useTenant<Automation>(`/automations/${id}`);
  return (
    <div className="-m-4 flex min-h-[calc(100dvh-4rem)] flex-col md:-m-6 lg:h-[calc(100dvh-4rem)]">
      <div className="border-b bg-surface px-3 py-2">
        <h1 className="sr-only">Workflow builder</h1>
        <Link href="/app/automations" className="inline-flex items-center gap-1.5 text-sm hover:underline">
          <ArrowLeft aria-hidden className="size-4" /> Automations
        </Link>
      </div>
      <div className="min-h-0 flex-1">
        <Await query={query}>{(automation) => <WorkflowBuilder key={automation.id} automation={automation} />}</Await>
      </div>
    </div>
  );
}
