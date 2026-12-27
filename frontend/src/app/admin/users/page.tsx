"use client";

import { DataTable, pagesProps, type Column } from "@/components/data-table";
import { Button } from "@/components/ui/button";
import { Badge, Empty, PageHeader } from "@/components/ui/display";
import { Confirm } from "@/components/ui/overlay";
import { useAdminChange, useAdminPages } from "@/lib/admin";
import { dateTime } from "@/lib/format";
import { useSession } from "@/lib/session";
import type { AccountUser } from "@/lib/types";

export default function AdminUsersPage() {
  const uid = useSession().user?.uid;
  const query = useAdminPages<AccountUser>("/users");
  const change = useAdminChange({ success: "User updated" });
  const setDisabled = (row: AccountUser, disabled: boolean) =>
    change.mutate({ path: `/users/${row.id}`, method: "PATCH", body: { disabled } });

  const columns: Column<AccountUser>[] = [
    {
      header: "User",
      cell: (row) => (
        <span>
          <span className="block font-medium">{row.name ?? row.email ?? row.id}</span>
          {row.name && <span className="text-muted-foreground">{row.email}</span>}
        </span>
      ),
    },
    { header: "Status", cell: (row) => <Badge tone={row.disabled ? "danger" : "success"}>{row.disabled ? "Disabled" : "Active"}</Badge> },
    { header: "Joined", cell: (row) => dateTime(row.created_at), secondary: true },
    { header: "Last seen", cell: (row) => dateTime(row.last_seen_at), secondary: true },
    {
      header: "Actions",
      cell: (row) => {
        if (row.id === uid) return "This is you";
        if (row.disabled) return <Button variant="ghost" size="sm" disabled={change.isPending} onClick={() => setDisabled(row, false)}>Enable</Button>;
        return (
          <Confirm
            title={`Disable ${row.name ?? row.email ?? "this user"}?`} description="They cannot sign in to any business until you enable them again."
            action="Disable" onConfirm={() => setDisabled(row, true)}
          >
            <Button variant="ghost" size="sm">Disable</Button>
          </Confirm>
        );
      },
    },
  ];
  return (
    <>
      <PageHeader title="Users" />
      <DataTable caption="Users" columns={columns} rowKey={(row) => row.id} {...pagesProps(query)} empty={<Empty title="No users yet" />} />
    </>
  );
}
