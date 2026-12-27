"use client";

import { Copy, UserPlus } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { DataTable, type Column } from "@/components/data-table";
import { Button } from "@/components/ui/button";
import { Empty, PageHeader } from "@/components/ui/display";
import { Field, Input, Select } from "@/components/ui/form";
import { Confirm, Dialog } from "@/components/ui/overlay";
import { useBusinessProfile, useMembers, useTenant, useTenantChange } from "@/lib/data";
import { dateTime, label } from "@/lib/format";
import { useBusiness, useSession } from "@/lib/session";
import type { Invitation, Member, Role } from "@/lib/types";

const ROLES: Record<Role, string> = {
  owner: "Everything, including billing and deleting customers",
  manager: "Everything except billing and deleting customers",
  sales_agent: "Conversations, leads, customers and orders",
  support_agent: "Conversations and customers",
};

export default function TeamPage() {
  const { role: myRole } = useBusiness();
  const uid = useSession().user?.uid;
  const timezone = useBusinessProfile().data?.timezone;
  const members = useMembers();
  const invitations = useTenant<Invitation[]>("/invitations");
  const [inviting, setInviting] = useState(false);
  const changeRole = useTenantChange({ success: "Role changed" });
  const remove = useTenantChange({ success: "Team member removed" });
  const revoke = useTenantChange({ success: "Invitation withdrawn" });

  // The server enforces the same rule: only owners manage owners and managers.
  const allowed = (role: Role) => myRole === "owner" || !["owner", "manager"].includes(role);

  const memberColumns: Column<Member>[] = [
    {
      header: "Name",
      cell: (row) => (
        <span>
          <span className="block font-medium">{row.name ?? row.email}{row.uid === uid && " (you)"}</span>
          <span className="text-muted-foreground">{row.email}</span>
        </span>
      ),
    },
    {
      header: "Role",
      cell: (row) => (
        <Select
          aria-label={`Role of ${row.name ?? row.email}`} className="w-40" value={row.role}
          disabled={!allowed(row.role) || row.uid === uid || changeRole.isPending}
          onChange={(event) => changeRole.mutate({ path: `/members/${row.uid}`, method: "PATCH", body: { role: event.target.value } })}
        >
          {(Object.keys(ROLES) as Role[]).map((role) => <option key={role} value={role} disabled={!allowed(role)}>{label(role)}</option>)}
        </Select>
      ),
    },
    { header: "Can use", cell: (row) => ROLES[row.role], secondary: true },
    {
      header: "Actions",
      cell: (row) =>
        allowed(row.role) && row.uid !== uid ? (
          <Confirm
            title={`Remove ${row.name ?? row.email}?`} action="Remove" description="They lose access straight away. Their past work stays."
            onConfirm={() => remove.mutate({ path: `/members/${row.uid}`, method: "DELETE" })}
          >
            <Button variant="ghost" size="sm">Remove</Button>
          </Confirm>
        ) : null,
    },
  ];
  const invitationColumns: Column<Invitation>[] = [
    { header: "Email", cell: (row) => row.email },
    { header: "Role", cell: (row) => label(row.role) },
    { header: "Expires", cell: (row) => dateTime(row.expires_at, timezone), secondary: true },
    {
      header: "Actions",
      cell: (row) => (
        <Button variant="ghost" size="sm" disabled={revoke.isPending} onClick={() => revoke.mutate({ path: `/invitations/${row.id}`, method: "DELETE" })}>
          Withdraw
        </Button>
      ),
    },
  ];

  return (
    <>
      <PageHeader title="Team members"><Button onClick={() => setInviting(true)}><UserPlus /> Invite someone</Button></PageHeader>
      <DataTable
        caption="Team members" columns={memberColumns} rows={members.data ?? []} rowKey={(row) => row.uid}
        loading={members.isPending} error={members.error} onRetry={() => void members.refetch()} empty={<Empty title="No team members" />}
      />
      <h2 className="mt-8 mb-3 text-lg font-semibold">Waiting to join</h2>
      <DataTable
        caption="Invitations" columns={invitationColumns} rows={invitations.data ?? []} rowKey={(row) => row.id}
        loading={invitations.isPending} error={invitations.error} onRetry={() => void invitations.refetch()}
        empty={<Empty title="No open invitations" />}
      />
      <Dialog open={inviting} onOpenChange={setInviting} title="Invite someone">
        <InviteForm allowed={allowed} />
      </Dialog>
    </>
  );
}

function InviteForm({ allowed }: { allowed: (role: Role) => boolean }) {
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("sales_agent");
  const [url, setUrl] = useState<string | null>(null);
  const invite = useTenantChange<{ accept_url: string }>({ onSuccess: (result) => setUrl(result.accept_url) });

  async function copy(text: string) {
    try {
      await navigator.clipboard.writeText(text);
      toast.success("Link copied");
    } catch {
      toast.error("Select the link and copy it yourself");
    }
  }

  if (url) {
    return (
      <div className="space-y-4">
        <p className="text-sm">
          Send this link to <strong>{email}</strong>. It works once, for that address only, for 7 days. We cannot show it again.
        </p>
        <Field label="Invitation link"><Input readOnly value={url} onFocus={(event) => event.target.select()} /></Field>
        <Button onClick={() => void copy(url)}><Copy /> Copy link</Button>
      </div>
    );
  }
  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault();
        invite.mutate({ path: "/invitations", method: "POST", body: { email: email.trim(), role } });
      }}
    >
      <Field label="Email" hint="They must sign in with this address"><Input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
      <Field label="Role" hint={ROLES[role]}>
        <Select value={role} onChange={(event) => setRole(event.target.value as Role)}>
          {(Object.keys(ROLES) as Role[]).filter(allowed).map((value) => <option key={value} value={value}>{label(value)}</option>)}
        </Select>
      </Field>
      <Button type="submit" disabled={invite.isPending}>Create invitation link</Button>
    </form>
  );
}
