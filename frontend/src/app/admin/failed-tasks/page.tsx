"use client";

import { DataTable, pagesProps, type Column } from "@/components/data-table";
import { Empty, PageHeader } from "@/components/ui/display";
import { useAdminPages } from "@/lib/admin";
import { dateTime, label } from "@/lib/format";

interface FailedTask {
  id: string;
  task: string;
  reference: Record<string, unknown>;
  error: string;
  created_at: string;
}

const COLUMNS: Column<FailedTask>[] = [
  { header: "When", cell: (row) => dateTime(row.created_at) },
  { header: "Task", cell: (row) => label(row.task) },
  { header: "Error", cell: (row) => <span className="break-all">{row.error}</span> },
  { header: "Reference", cell: (row) => <code className="text-xs break-all">{JSON.stringify(row.reference)}</code>, secondary: true },
];

export default function FailedTasksPage() {
  const query = useAdminPages<FailedTask>("/dead-letters");
  return (
    <>
      <PageHeader title="Failed tasks" description="Background work that failed after every retry. References are record IDs, never message text." />
      <DataTable caption="Failed tasks" columns={COLUMNS} rowKey={(row) => row.id} {...pagesProps(query)} empty={<Empty title="No failed tasks" />} />
    </>
  );
}
