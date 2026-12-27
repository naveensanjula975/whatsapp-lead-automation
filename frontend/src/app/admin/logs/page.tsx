"use client";

import { DataTable, pagesProps, type Column } from "@/components/data-table";
import { Empty, PageHeader } from "@/components/ui/display";
import { useAdminPages } from "@/lib/admin";
import { dateTime, label } from "@/lib/format";

interface LogEntry {
  id: string;
  actor: string;
  action: string;
  target: string | null;
  details: Record<string, unknown> | null;
  created_at: string;
}

const COLUMNS: Column<LogEntry>[] = [
  { header: "When", cell: (row) => dateTime(row.created_at) },
  { header: "Action", cell: (row) => label(row.action.replaceAll(".", " ")) },
  { header: "By", cell: (row) => <code className="text-xs">{row.actor}</code>, secondary: true },
  { header: "Target", cell: (row) => <code className="text-xs">{row.target}</code>, secondary: true },
  {
    header: "Details", secondary: true,
    cell: (row) => row.details && Object.keys(row.details).length > 0 && <code className="text-xs break-all">{JSON.stringify(row.details)}</code>,
  },
];

export default function SystemLogsPage() {
  const query = useAdminPages<LogEntry>("/logs");
  return (
    <>
      <PageHeader title="System logs" description="Actions taken by platform administrators. Server logs are kept by your hosting provider." />
      <DataTable caption="System logs" columns={COLUMNS} rowKey={(row) => row.id} {...pagesProps(query)} empty={<Empty title="Nothing recorded yet" />} />
    </>
  );
}
