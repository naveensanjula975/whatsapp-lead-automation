"use client";

import { Plus, ShoppingBag } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { OrderForm } from "@/components/catalog/order-form";
import { DataTable, pagesProps, type Column } from "@/components/data-table";
import { Button } from "@/components/ui/button";
import { Await, Badge, Empty, PageHeader, SimulatedBadge, type Tone } from "@/components/ui/display";
import { Field, Select } from "@/components/ui/form";
import { Confirm, Dialog } from "@/components/ui/overlay";
import { useBusinessProfile, useTenant, useTenantChange, useTenantPages } from "@/lib/data";
import { dateTime, label, money } from "@/lib/format";
import { useBusiness } from "@/lib/session";
import type { Order, OrderStatus } from "@/lib/types";
import { useRecord } from "@/lib/use-record";

const TONES: Record<OrderStatus, Tone> = {
  pending: "person", confirmed: "ai", shipped: "ai", delivered: "success", cancelled: "neutral",
};
/** The usual next step, matching the transitions the server allows. */
const NEXT: Partial<Record<OrderStatus, { to: OrderStatus; action: string }>> = {
  pending: { to: "confirmed", action: "Confirm order" },
  confirmed: { to: "shipped", action: "Mark as shipped" },
  shipped: { to: "delivered", action: "Mark as delivered" },
};

export default function OrdersPage() {
  const { can } = useBusiness();
  const { id, open, close } = useRecord();
  const router = useRouter();
  const customer = useSearchParams().get("customer");
  const [adding, setAdding] = useState(false);
  const [status, setStatus] = useState("");
  const timezone = useBusinessProfile().data?.timezone;
  const query = useTenantPages<Order>("/orders", { status });

  const columns: Column<Order>[] = [
    {
      header: "Order",
      cell: (row) => <button type="button" onClick={() => open(row.id)} className="font-medium hover:underline">{row.number}</button>,
    },
    { header: "Recipient", cell: (row) => row.delivery.recipient },
    { header: "Status", cell: (row) => <Badge tone={TONES[row.status]}>{label(row.status)}</Badge> },
    { header: "Payment", cell: (row) => label(row.payment_status), secondary: true },
    { header: "Total", cell: (row) => money(row.total_minor, row.currency), numeric: true },
    { header: "Created", cell: (row) => dateTime(row.created_at, timezone), secondary: true },
  ];

  return (
    <>
      <PageHeader title="Orders" description="Confirming an order takes its items out of stock.">
        {can("orders:write") && <Button onClick={() => setAdding(true)}><Plus /> Create order</Button>}
      </PageHeader>
      <Select aria-label="Status" className="mb-4 max-w-xs" value={status} onChange={(event) => setStatus(event.target.value)}>
        <option value="">Any status</option>
        {Object.keys(TONES).map((value) => <option key={value} value={value}>{label(value)}</option>)}
      </Select>
      <DataTable
        caption="Orders" columns={columns} rowKey={(row) => row.id} {...pagesProps(query)}
        empty={<Empty icon={ShoppingBag} title={status ? "No orders with this status" : "No orders yet"}>Create one when a customer agrees to buy.</Empty>}
      />
      {can("orders:write") && (
        <Dialog
          open={adding || Boolean(customer)} title="Create order" variant="side"
          onOpenChange={(value) => {
            setAdding(value);
            if (!value && customer) close();
          }}
        >
          <OrderForm
            customerId={customer}
            onDone={(order) => {
              setAdding(false);
              router.replace(`/app/orders?id=${order.id}`);
            }}
          />
        </Dialog>
      )}
      <Dialog open={Boolean(id)} onOpenChange={(value) => !value && close()} title="Order" variant="side">
        {id && <OrderDetail id={id} timezone={timezone} />}
      </Dialog>
    </>
  );
}

function OrderDetail({ id, timezone }: { id: string; timezone?: string }) {
  const { can } = useBusiness();
  const query = useTenant<Order>(`/orders/${id}`);
  const change = useTenantChange<Order>({ success: "Order updated" });
  const update = (body: Partial<Order>) => change.mutate({ path: `/orders/${id}`, method: "PATCH", body });
  const editable = can("orders:write");
  return (
    <Await query={query}>
      {(order) => {
        const next = NEXT[order.status];
        return (
          <div className="space-y-6 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-base font-semibold">{order.number}</span>
              <Badge tone={TONES[order.status]}>{label(order.status)}</Badge>
              {order.is_synthetic && <SimulatedBadge>Synthetic order</SimulatedBadge>}
            </div>
            <table className="w-full">
              <caption className="sr-only">Items in this order</caption>
              <tbody className="divide-y">
                {order.lines.map((line, index) => (
                  <tr key={index}>
                    <th scope="row" className="py-2 text-left font-normal">
                      {line.quantity} × {line.name}
                      {line.option && <span className="block text-muted-foreground">{line.option}</span>}
                    </th>
                    <td className="py-2 text-right tabular-nums">{money(line.quantity * line.unit_price_minor, order.currency)}</td>
                  </tr>
                ))}
                <tr>
                  <th scope="row" className="py-2 text-left font-normal">Delivery</th>
                  <td className="py-2 text-right tabular-nums">{money(order.delivery_fee_minor, order.currency)}</td>
                </tr>
                <tr className="font-semibold">
                  <th scope="row" className="py-2 text-left">Total</th>
                  <td className="py-2 text-right tabular-nums">{money(order.total_minor, order.currency)}</td>
                </tr>
              </tbody>
            </table>
            <div>
              <h3 className="mb-1 font-semibold">Deliver to</h3>
              <p>{order.delivery.recipient}, {order.delivery.phone}</p>
              <p className="whitespace-pre-wrap">{order.delivery.address}</p>
              {order.delivery.city && <p>{order.delivery.city}</p>}
              {order.delivery.notes && <p className="text-muted-foreground">{order.delivery.notes}</p>}
            </div>
            <p className="text-muted-foreground">Created {dateTime(order.created_at, timezone)}</p>
            {editable && (
              <>
                <Field label={`Payment${order.payment_method ? `, ${order.payment_method}` : ""}`} hint="This records a payment made elsewhere. It does not move money.">
                  <Select
                    value={order.payment_status} disabled={change.isPending}
                    onChange={(event) => update({ payment_status: event.target.value as Order["payment_status"] })}
                  >
                    <option value="unpaid">Unpaid</option>
                    <option value="paid">Paid</option>
                    <option value="refunded" disabled={order.payment_status === "unpaid"}>Refunded</option>
                  </Select>
                </Field>
                <div className="flex flex-wrap gap-2">
                  {next && <Button disabled={change.isPending} onClick={() => update({ status: next.to })}>{next.action}</Button>}
                  {(order.status === "pending" || order.status === "confirmed") && (
                    <Confirm
                      title="Cancel this order?" action="Cancel order" onConfirm={() => update({ status: "cancelled" })}
                      description="A cancelled order cannot be reopened. If it was confirmed, its items go back into stock."
                    >
                      <Button variant="danger" disabled={change.isPending}>Cancel order</Button>
                    </Confirm>
                  )}
                </div>
              </>
            )}
          </div>
        );
      }}
    </Await>
  );
}
