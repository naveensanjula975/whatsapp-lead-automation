import { describe, expect, it } from "vitest";

import type { ConditionNode, Graph } from "@/lib/types";
import {
  ACTIONS, conditionFor, delayText, describe as describeStep, FOLLOWUP_GRAPH, makesLoop, missing, newAction, STARTER_GRAPH,
  toCanvas, toGraph,
} from "@/lib/workflow";

const BRANCHED: Graph = {
  nodes: [
    { id: "start", type: "trigger", position: { x: 0, y: 0 }, trigger: "message_received" },
    { id: "check", type: "condition", position: { x: 0, y: 160 }, field: "business_open", operator: "is_true" },
    { id: "a", type: "action", position: { x: -100, y: 320 }, action: { kind: "add_tag", tag: "open" } },
    { id: "b", type: "action", position: { x: 100, y: 320 }, action: { kind: "add_tag", tag: "closed" } },
  ],
  edges: [
    { source: "start", target: "check", branch: null },
    { source: "check", target: "a", branch: "yes" },
    { source: "check", target: "b", branch: "no" },
  ],
};

describe("workflow graph", () => {
  it.each([["starter", STARTER_GRAPH], ["follow-up", FOLLOWUP_GRAPH], ["branched", BRANCHED]])(
    "survives a round trip through the canvas: %s", (_, graph) => {
      const { nodes, edges } = toCanvas(graph);
      expect(toGraph(nodes, edges)).toEqual(graph);
    },
  );

  it("finds loops of any length", () => {
    const edges = [{ source: "a", target: "b" }, { source: "b", target: "c" }];
    expect(makesLoop(edges, "c", "a")).toBe(true);
    expect(makesLoop(edges, "a", "a")).toBe(true);
    expect(makesLoop(edges, "a", "c")).toBe(false);
  });
});

describe("workflow steps", () => {
  const step = (action: ReturnType<typeof newAction>) => ({ id: "x", type: "action" as const, position: { x: 0, y: 0 }, action });

  it("asks for what a new step needs", () => {
    const ready = (Object.keys(ACTIONS) as (keyof typeof ACTIONS)[]).filter((kind) => !missing(step(newAction(kind))));
    expect(ready.sort()).toEqual(["generate_ai_reply", "stop_automation", "update_lead_status"]);
  });

  it("accepts either text or a template for a follow-up", () => {
    const followup = newAction("schedule_followup");
    expect(missing(step({ ...followup, text: "Hello" }))).toBeNull();
    expect(missing(step({ ...followup, template_id: "t1" }))).toBeNull();
    expect(missing(step({ ...followup, text: "   " }))).not.toBeNull();
  });

  it("resets the comparison when the field changes", () => {
    const node: ConditionNode = { id: "c", type: "condition", position: { x: 0, y: 0 }, field: "language", operator: "contains", value: "si" };
    expect(conditionFor(node, "lead_score")).toMatchObject({ field: "lead_score", operator: "at_least", value: 50 });
    expect(conditionFor(node, "business_open").operator).toBe("is_true");
  });

  it("describes delays in the largest whole unit", () => {
    expect([1, 90, 60, 1440, 4320].map(delayText)).toEqual(["1 minute", "90 minutes", "1 hour", "1 day", "3 days"]);
    expect(describeStep(step(newAction("schedule_followup")))).toBe("After 2 hours");
  });
});
