import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { DataTable, type Column } from "@/components/data-table";
import { Composer } from "@/components/inbox/composer";
import { MessageBubble } from "@/components/inbox/message-bubble";
import { ControlBar } from "@/components/inbox/thread";
import { HandoverDemo } from "@/components/marketing/handover-demo";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/form";
import { Confirm } from "@/components/ui/overlay";
import type { Conversation, Message } from "@/lib/types";

const mutate = vi.hoisted(() => vi.fn());

vi.mock("@/lib/data", async (original) => ({
  ...(await original<typeof import("@/lib/data")>()),
  useTenantChange: () => ({ mutate, isPending: false }),
  useBusinessProfile: () => ({ data: undefined }),
}));

beforeEach(() => mutate.mockReset());

function conversation(changes: Partial<Conversation> = {}): Conversation {
  return {
    id: "c1", customer_id: "p1", lead_id: "l1", customer_name: "Amaya", customer_phone: null, mode: "ai", status: "open",
    needs_human: false, assigned_to: null, unread_count: 0, last_message_text: "Hello",
    last_message_at: new Date().toISOString(), last_inbound_at: new Date().toISOString(), summary: null, is_synthetic: true,
    ...changes,
  };
}

describe("ControlBar", () => {
  it("lets a person take over from the AI", async () => {
    render(<ControlBar conversation={conversation()} canReply />);
    expect(screen.getByRole("status")).toHaveTextContent("AI is answering");
    await userEvent.click(screen.getByRole("button", { name: "Take over" }));
    expect(mutate).toHaveBeenCalledWith({ path: "/conversations/c1", method: "PATCH", body: { mode: "human" } });
  });

  it("resumes the AI only when asked", async () => {
    render(<ControlBar conversation={conversation({ mode: "human", needs_human: true })} canReply />);
    expect(screen.getByRole("status")).toHaveTextContent("This customer needs a person");
    await userEvent.click(screen.getByRole("button", { name: "Resume AI" }));
    expect(mutate).toHaveBeenCalledWith(expect.objectContaining({ body: { mode: "ai" } }));
  });

  it("shows no controls to someone who may not reply", () => {
    render(<ControlBar conversation={conversation({ mode: "human" })} canReply={false} />);
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(screen.queryByRole("switch")).not.toBeInTheDocument();
  });
});

describe("Composer", () => {
  it("sends on Enter, with a key that stops duplicates", async () => {
    render(<Composer conversation={conversation({ mode: "human" })} />);
    await userEvent.type(screen.getByRole("textbox", { name: "Reply" }), "Of course!{Enter}{Enter}");
    // The mocked request never completes, so the second press is a retry of the same message.
    const [first, second] = mutate.mock.calls.map(([request]) => request.body);
    expect(first.content).toEqual({ kind: "text", text: "Of course!" });
    expect(first.idempotency_key).toBeTruthy();
    expect(second.idempotency_key).toBe(first.idempotency_key);
  });

  it("starts a new line on Shift and Enter", async () => {
    render(<Composer conversation={conversation({ mode: "human" })} />);
    const box = screen.getByRole("textbox", { name: "Reply" });
    await userEvent.type(box, "One{Shift>}{Enter}{/Shift}Two");
    expect(box).toHaveValue("One\nTwo");
    expect(mutate).not.toHaveBeenCalled();
  });

  it("offers only templates after the 24-hour window", () => {
    const old = new Date(Date.now() - 25 * 3_600_000).toISOString();
    render(<Composer conversation={conversation({ mode: "human", last_inbound_at: old })} />);
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Choose template" })).toBeInTheDocument();
  });
});

describe("MessageBubble", () => {
  const message: Message = {
    id: "m1", conversation_id: "c1", direction: "in", sender: "customer", sender_id: null, kind: "text", text: "Hello",
    content: null, attachment: null, status: "received", error_code: null, is_simulated: true, created_at: "2026-03-02T06:00:00Z",
  };

  it("never renders customer text as HTML", () => {
    const text = '<img src=x onerror="alert(1)">';
    const { container } = render(<ul><MessageBubble message={{ ...message, text }} /></ul>);
    expect(screen.getByText(text)).toBeInTheDocument();
    expect(container.querySelector("img")).toBeNull();
  });

  it("explains a failed message in plain words", () => {
    render(
      <ul><MessageBubble message={{ ...message, direction: "out", sender: "agent", status: "failed", error_code: "messaging_window_closed" }} /></ul>,
    );
    expect(screen.getByText("Not sent")).toBeInTheDocument();
    expect(screen.getByText(/24-hour window had closed/)).toBeInTheDocument();
  });
});

describe("DataTable", () => {
  const columns: Column<{ id: string; name: string }>[] = [{ header: "Name", cell: (row) => row.name }];
  const base = { caption: "People", columns, rowKey: (row: { id: string }) => row.id, empty: <p>Nobody yet</p> };

  it("labels its table and loads more", async () => {
    const onMore = vi.fn();
    render(<DataTable {...base} rows={[{ id: "1", name: "Amaya" }]} hasMore onMore={onMore} />);
    expect(within(screen.getByRole("table", { name: "People" })).getByRole("cell", { name: "Amaya" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Load more" }));
    expect(onMore).toHaveBeenCalledOnce();
  });

  it("shows loading, error and empty states", async () => {
    const onRetry = vi.fn();
    const { rerender } = render(<DataTable {...base} rows={[]} loading />);
    expect(screen.getByRole("status", { name: "Loading" })).toBeInTheDocument();
    rerender(<DataTable {...base} rows={[]} error={new Error("No connection")} onRetry={onRetry} />);
    expect(screen.getByRole("alert")).toHaveTextContent("No connection");
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(onRetry).toHaveBeenCalledOnce();
    rerender(<DataTable {...base} rows={[]} />);
    expect(screen.getByText("Nobody yet")).toBeInTheDocument();
  });
});

describe("shared controls", () => {
  it("asks before a destructive action", async () => {
    const onConfirm = vi.fn();
    render(<Confirm title="Delete item?" description="This cannot be undone." action="Delete item" onConfirm={onConfirm}><Button>Delete</Button></Confirm>);
    await userEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(onConfirm).not.toHaveBeenCalled();
    await userEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Delete item" }));
    expect(onConfirm).toHaveBeenCalledOnce();
  });

  it("connects a field to its error", () => {
    render(<Field label="Email" error="Enter an email address"><Input /></Field>);
    const input = screen.getByRole("textbox", { name: "Email" });
    expect(input).toBeInvalid();
    expect(input).toHaveAccessibleDescription("Enter an email address");
  });

  it("demonstrates the handover on the landing page", async () => {
    render(<HandoverDemo />);
    await userEvent.click(screen.getByRole("button", { name: "Take over" }));
    expect(screen.getByText("You are answering. The AI is silent.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Resume AI" })).toBeInTheDocument();
  });
});
