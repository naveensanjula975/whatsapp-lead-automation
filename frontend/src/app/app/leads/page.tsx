"use client";

import { Plus } from "lucide-react";
import { useState } from "react";

import { ExportButton } from "@/components/export-button";
import { LeadBoard } from "@/components/leads/lead-board";
import { LeadDetail } from "@/components/leads/lead-detail";
import { LeadTable } from "@/components/leads/lead-table";
import { NewLeadDialog } from "@/components/leads/new-lead-dialog";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/ui/display";
import { Dialog, Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/overlay";
import { useBusiness } from "@/lib/session";
import { useRecord } from "@/lib/use-record";

export default function LeadsPage() {
  const { can } = useBusiness();
  const { id, close } = useRecord();
  const [adding, setAdding] = useState(false);
  return (
    <>
      <PageHeader title="Leads" description="Everyone who might buy, and how far along they are.">
        {can("data:export") && <ExportButton path="/leads/export" filename="leads.csv" />}
        {can("leads:write") && <Button onClick={() => setAdding(true)}><Plus /> Add lead</Button>}
      </PageHeader>
      <Tabs defaultValue="board">
        <TabsList aria-label="View" className="mb-4">
          <TabsTrigger value="board">Board</TabsTrigger>
          <TabsTrigger value="table">Table</TabsTrigger>
        </TabsList>
        <TabsContent value="board"><LeadBoard /></TabsContent>
        <TabsContent value="table"><LeadTable /></TabsContent>
      </Tabs>
      <NewLeadDialog open={adding} onOpenChange={setAdding} />
      <Dialog open={Boolean(id)} onOpenChange={(open) => !open && close()} title="Lead" variant="side">
        {id && <LeadDetail key={id} id={id} />}
      </Dialog>
    </>
  );
}
