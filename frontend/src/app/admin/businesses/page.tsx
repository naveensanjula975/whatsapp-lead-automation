"use client";

import { DataTable, pagesProps, type Column } from "@/components/data-table";
import { Button } from "@/components/ui/button";
import { Badge, Empty, PageHeader, SimulatedBadge } from "@/components/ui/display";
import { Confirm } from "@/components/ui/overlay";
import { useAdminChange, useAdminPages, type AdminBusiness } from "@/lib/admin";
import { label } from "@/lib/format";

export default function AdminBusinessesPage() {
  const query = useAdminPages<AdminBusiness>("/businesses");
  const change = useAdminChange({ success: "Business updated" });
  const update = (row: AdminBusiness, body: object) => change.mutate({ path: `/businesses/${row.id}`, method: "PATCH", body });

  const columns: Column<AdminBusiness>[] = [
    {
      header: "Business",
      cell: (row) => (
        <span className="flex flex-wrap items-center gap-2">
          <span className="font-medium">{row.name}</span>
          {row.is_demo && <SimulatedBadge>Demo data</SimulatedBadge>}
        </span>
      ),
    },
    { header: "Industry", cell: (row) => label(row.industry), secondary: true },
    { header: "Plan", cell: (row) => label(row.subscription.plan), secondary: true },
    { header: "Status", cell: (row) => <Badge tone={row.status === "active" ? "success" : "danger"}>{label(row.status)}</Badge> },
    {
      header: "Healthcare review",
      cell: (row) => {
        if (row.industry !== "healthcare") return "Not needed";
        return row.healthcare_review_approved ? (
          <Confirm
            title={`Withdraw approval for ${row.name}?`} action="Withdraw approval" onConfirm={() => update(row, { healthcare_review_approved: false })}
            description="Messages about health will go to a person again and will not be sent to an AI provider."
          >
            <Button variant="outline" size="sm">Withdraw approval</Button>
          </Confirm>
        ) : (
          <Confirm
            title={`Approve ${row.name}?`} action="Approve review" onConfirm={() => update(row, { healthcare_review_approved: true })}
            description="Approve only after a privacy and compliance review is finished and recorded. Health-related messages may then be sent to the AI provider."
          >
            <Button variant="outline" size="sm">Approve review</Button>
          </Confirm>
        );
      },
      secondary: true,
    },
    {
      header: "Actions",
      cell: (row) =>
        row.status === "active" ? (
          <Confirm
            title={`Suspend ${row.name}?`} action="Suspend" onConfirm={() => update(row, { suspended: true })}
            description="The team loses access, and automatic replies stop. Nothing is deleted."
          >
            <Button variant="ghost" size="sm">Suspend</Button>
          </Confirm>
        ) : (
          <Button variant="ghost" size="sm" disabled={change.isPending} onClick={() => update(row, { suspended: false })}>Restore</Button>
        ),
    },
  ];
  return (
    <>
      <PageHeader title="Businesses" />
      <DataTable caption="Businesses" columns={columns} rowKey={(row) => row.id} {...pagesProps(query)} empty={<Empty title="No businesses yet" />} />
    </>
  );
}
