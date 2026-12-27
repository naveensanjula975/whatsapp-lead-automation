/** Workflow vocabulary, plus conversion between the API's graph and the canvas. No React here. */

import type { Edge, Node } from "@xyflow/react";

import { label } from "@/lib/format";
import type {
  ActionKind, ConditionField, ConditionNode, Graph, GraphNode, Operator, Trigger, WorkflowAction,
} from "@/lib/types";

export const TRIGGERS: Record<Trigger, string> = {
  message_received: "Customer sends a message",
  ad_lead_created: "New lead from an ad",
  keyword_detected: "Message contains a keyword",
  lead_status_changed: "Lead status changes",
  customer_inactive: "Customer goes quiet",
  order_confirmed: "Order is confirmed",
  appointment_approaching: "Appointment is coming up",
  business_hours_changed: "Business opens or closes",
};

export const ACTIONS: Record<ActionKind, string> = {
  send_message: "Send message",
  send_template: "Send approved template",
  generate_ai_reply: "Reply with AI",
  update_lead_status: "Change lead status",
  add_tag: "Add tag",
  assign_agent: "Assign to a team member",
  schedule_followup: "Schedule follow-up",
  notify_staff: "Notify the team",
  create_task: "Create internal task",
  stop_automation: "Stop here",
};

export const FIELDS: Record<ConditionField, { text: string; kind: "text" | "number" | "boolean" }> = {
  language: { text: "Customer's language", kind: "text" },
  lead_score: { text: "Lead score", kind: "number" },
  lead_status: { text: "Lead status", kind: "text" },
  source: { text: "Lead source", kind: "text" },
  ad_id: { text: "Ad ID", kind: "text" },
  product_interest: { text: "Product interest", kind: "text" },
  business_open: { text: "Business is open", kind: "boolean" },
  consent: { text: "Customer's consent", kind: "text" },
  window_open: { text: "24-hour window is open", kind: "boolean" },
  assigned_agent: { text: "Assigned team member", kind: "text" },
  is_first_message: { text: "This is their first message", kind: "boolean" },
};

export const OPERATORS: Record<Operator, string> = {
  equals: "is", not_equals: "is not", at_least: "is at least", at_most: "is at most", contains: "contains",
  is_true: "is true", is_false: "is not true", is_set: "has any value",
};

/** Comparisons the server accepts for each kind of field. */
export function operatorsFor(field: ConditionField): Operator[] {
  const { kind } = FIELDS[field];
  if (kind === "boolean") return ["is_true", "is_false"];
  if (kind === "number") return ["at_least", "at_most", "equals", "not_equals"];
  return ["equals", "not_equals", "contains", "is_set"];
}

export function conditionFor(node: ConditionNode, field: ConditionField): ConditionNode {
  return { ...node, field, operator: operatorsFor(field)[0]!, value: FIELDS[field].kind === "number" ? 50 : "" };
}

export function newAction(kind: ActionKind): WorkflowAction {
  switch (kind) {
    case "send_message":
    case "notify_staff":
    case "create_task":
      return { kind, text: "" };
    case "send_template":
      return { kind, template_id: "" };
    case "update_lead_status":
      return { kind, status: "contacted" };
    case "add_tag":
      return { kind, tag: "" };
    case "assign_agent":
      return { kind, uid: "" };
    case "schedule_followup":
      return { kind, delay_minutes: 120, text: "", template_id: null, only_interested: false };
    default:
      return { kind };
  }
}

export function delayText(minutes: number) {
  const [amount, unit] = minutes % 1440 === 0 ? [minutes / 1440, "day"] : minutes % 60 === 0 ? [minutes / 60, "hour"] : [minutes, "minute"];
  return `${amount} ${unit}${amount === 1 ? "" : "s"}`;
}

/** One line that says what a step does. */
export function describe(node: GraphNode): string {
  if (node.type === "trigger") {
    if (node.trigger === "keyword_detected") return node.keywords?.join(", ") || "Add a keyword";
    if (node.trigger === "lead_status_changed") return node.to_status ? `To ${label(node.to_status)}` : "To any status";
    if (node.trigger === "customer_inactive") return `For ${node.inactive_hours ?? 24} hours`;
    if (node.trigger === "appointment_approaching") return `${node.hours_before ?? 24} hours before`;
    if (node.trigger === "business_hours_changed") return node.becomes === "closed" ? "When it closes" : "When it opens";
    return "";
  }
  if (node.type === "condition") {
    const value = ["is_true", "is_false", "is_set"].includes(node.operator) ? "" : ` ${node.value ?? ""}`;
    return `${OPERATORS[node.operator]}${value}`;
  }
  const { action } = node;
  if (action.kind === "schedule_followup") return `After ${delayText(action.delay_minutes ?? 0)}`;
  if (action.kind === "update_lead_status") return `To ${label(action.status ?? "")}`;
  return action.text || action.tag || "";
}

/** What a step still needs before it can be saved, or null. The server checks the rest on publishing. */
export function missing(node: GraphNode): string | null {
  if (node.type !== "action") return null;
  const { action } = node;
  switch (action.kind) {
    case "send_message":
    case "notify_staff":
    case "create_task":
      return action.text?.trim() ? null : "Write the text";
    case "send_template":
      return action.template_id ? null : "Select a template";
    case "add_tag":
      return action.tag?.trim() ? null : "Enter a tag";
    case "assign_agent":
      return action.uid ? null : "Choose a team member";
    case "schedule_followup":
      return action.text?.trim() || action.template_id ? null : "Write the text or select a template";
    default:
      return null;
  }
}

export function titleOf(node: GraphNode) {
  if (node.type === "trigger") return TRIGGERS[node.trigger];
  return node.type === "condition" ? FIELDS[node.field].text : ACTIONS[node.action.kind];
}

export type CanvasNode = Node<{ step: GraphNode; problem?: string }>;

export function toCanvas(graph: Graph): { nodes: CanvasNode[]; edges: Edge[] } {
  return {
    nodes: graph.nodes.map((step) => ({ id: step.id, type: step.type, position: step.position, data: { step } })),
    edges: graph.edges.map((edge) => canvasEdge(edge.source, edge.target, edge.branch ?? null)),
  };
}

export function canvasEdge(source: string, target: string, branch: string | null): Edge {
  return {
    id: `${source}-${branch ?? "next"}-${target}`, source, target, sourceHandle: branch,
    label: branch ? label(branch) : undefined,
  };
}

export function toGraph(nodes: CanvasNode[], edges: Edge[]): Graph {
  return {
    nodes: nodes.map((node) => ({ ...node.data.step, position: { x: node.position.x, y: node.position.y } })),
    edges: edges.map((edge) => ({
      source: edge.source, target: edge.target,
      branch: edge.sourceHandle === "yes" || edge.sourceHandle === "no" ? edge.sourceHandle : null,
    })),
  };
}

/** Would this connection make a loop? The server checks again before publishing. */
export function makesLoop(edges: Pick<Edge, "source" | "target">[], source: string, target: string) {
  const waiting = [target];
  const seen = new Set<string>();
  while (waiting.length) {
    const current = waiting.pop()!;
    if (current === source) return true;
    if (seen.has(current)) continue;
    seen.add(current);
    waiting.push(...edges.filter((edge) => edge.source === current).map((edge) => edge.target));
  }
  return false;
}

export const STARTER_GRAPH: Graph = {
  nodes: [
    { id: "start", type: "trigger", position: { x: 0, y: 0 }, trigger: "message_received" },
    { id: "step1", type: "action", position: { x: 0, y: 160 }, action: { kind: "notify_staff", text: "New message received" } },
  ],
  edges: [{ source: "start", target: "step1", branch: null }],
};

export const FOLLOWUP_GRAPH: Graph = {
  nodes: [
    { id: "start", type: "trigger", position: { x: 0, y: 0 }, trigger: "message_received" },
    {
      id: "step1", type: "action", position: { x: 0, y: 160 },
      action: {
        kind: "schedule_followup", delay_minutes: 120, text: "Is there anything else you would like to know?",
        template_id: null, only_interested: false,
      },
    },
  ],
  edges: [{ source: "start", target: "step1", branch: null }],
};
