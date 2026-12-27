"use client";

import "@xyflow/react/dist/style.css";

import {
  Background, Controls, ReactFlow, useEdgesState, useNodesState, type Connection, type Edge,
} from "@xyflow/react";
import { GitBranch, Play, Trash2 } from "lucide-react";
import { useTheme } from "next-themes";
import { useCallback, useEffect, useMemo, useState } from "react";
import { toast } from "sonner";

import { StepEditor } from "@/components/workflow/step-editor";
import { StepNode } from "@/components/workflow/step-node";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/display";
import { Field, Input, Select } from "@/components/ui/form";
import { ApiError } from "@/lib/api";
import { useTenantChange } from "@/lib/data";
import type { Automation, GraphNode, GraphProblem } from "@/lib/types";
import { canvasEdge, makesLoop, missing, newAction, titleOf, toCanvas, toGraph, type CanvasNode } from "@/lib/workflow";

const nodeTypes = { trigger: StepNode, condition: StepNode, action: StepNode };

export function WorkflowBuilder({ automation }: { automation: Automation }) {
  const { resolvedTheme } = useTheme();
  const [initial] = useState(() => toCanvas(automation.draft));
  const [nodes, setNodes, onNodesChange] = useNodesState<CanvasNode>(initial.nodes);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>(initial.edges);
  const [name, setName] = useState(automation.name);
  const [selected, setSelected] = useState<string | null>(null);
  const [problems, setProblems] = useState<GraphProblem[]>([]);
  const change = useTenantChange<Automation>();

  const body = useMemo(() => ({ name: name.trim(), draft: toGraph(nodes, edges) }), [name, nodes, edges]);
  const current = JSON.stringify(body);
  const [saved, setSaved] = useState(current);
  const dirty = current !== saved;
  const path = `/automations/${automation.id}`;

  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const connect = useCallback(
    (source: string, target: string | null, branch: string | null) => {
      setEdges((all) => {
        // A step leads to one next step per branch, so a new connection replaces the old one.
        const others = all.filter((edge) => !(edge.source === source && (edge.sourceHandle ?? null) === branch));
        if (!target) return others;
        if (makesLoop(others, source, target)) {
          toast.error("That connection would make the workflow repeat forever");
          return all;
        }
        return [...others, canvasEdge(source, target, branch)];
      });
    },
    [setEdges],
  );

  function addStep(type: "condition" | "action") {
    let number = nodes.length;
    while (nodes.some((node) => node.id === `step${number}`)) number += 1;
    const id = `step${number}`;
    const from = nodes.find((node) => node.id === selected) ?? nodes.at(-1);
    const position = { x: from?.position.x ?? 0, y: (from?.position.y ?? 0) + 170 };
    const step: GraphNode =
      type === "condition"
        ? { id, type, position, field: "lead_score", operator: "at_least", value: 50 }
        : { id, type, position, action: newAction("send_message") };
    setNodes((all) => [...all, { id, type, position, data: { step } }]);
    if (from) {
      const taken = (branch: string | null) => edges.some((e) => e.source === from.id && (e.sourceHandle ?? null) === branch);
      const free = from.data.step.type === "condition" ? ["yes", "no"].find((b) => !taken(b)) : taken(null) ? undefined : null;
      if (free !== undefined) connect(from.id, id, free);
    }
    setSelected(id);
  }

  function removeStep(id: string) {
    setNodes((all) => all.filter((node) => node.id !== id));
    setEdges((all) => all.filter((edge) => edge.source !== id && edge.target !== id));
    setSelected(null);
  }

  async function save() {
    const unfinished = nodes.flatMap((node) => {
      const message = missing(node.data.step);
      return message ? [{ node_id: node.id, message }] : [];
    });
    setProblems(unfinished);
    if (unfinished.length || !body.name) {
      toast.error(body.name ? "Finish the highlighted steps first" : "Give the automation a name");
      return false;
    }
    try {
      await change.mutateAsync({ path, method: "PUT", body });
      setSaved(current);
      return true;
    } catch {
      return false; // The error has already been shown.
    }
  }

  async function publish() {
    if (dirty && !(await save())) return;
    try {
      await change.mutateAsync({ path: `${path}/publish`, method: "POST" });
      setProblems([]);
      toast.success("Automation published");
    } catch (error) {
      if (error instanceof ApiError && error.code === "invalid_workflow") setProblems(error.details as GraphProblem[]);
    }
  }

  const shown = nodes.map((node) => ({
    ...node, selected: node.id === selected,
    data: { ...node.data, problem: problems.find((p) => p.node_id === node.id)?.message },
  }));
  const step = nodes.find((node) => node.id === selected)?.data.step;
  const general = problems.filter((problem) => !problem.node_id);

  return (
    <div className="flex h-full flex-col">
      <div className="flex flex-wrap items-center gap-2 border-b bg-surface p-3">
        <Input aria-label="Automation name" className="w-64 font-medium" maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
        <Badge tone={automation.status === "active" ? "success" : "neutral"}>
          {automation.status === "draft" ? "Not published" : `Version ${automation.version}, ${automation.status}`}
        </Badge>
        <span role="status" className="text-sm text-muted-foreground">{dirty ? "Unsaved changes" : "Saved"}</span>
        <span className="flex-1" />
        <Button variant="outline" onClick={() => addStep("condition")}><GitBranch /> Add condition</Button>
        <Button variant="outline" onClick={() => addStep("action")}><Play /> Add action</Button>
        <Button variant="outline" disabled={!dirty || change.isPending} onClick={() => void save()}>Save draft</Button>
        <Button disabled={change.isPending} onClick={() => void publish()}>Publish</Button>
      </div>
      {general.length > 0 && (
        <ul role="alert" className="border-b bg-danger-soft px-4 py-2 text-sm text-danger">
          {general.map((problem) => <li key={problem.message}>{problem.message}</li>)}
        </ul>
      )}
      <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
        <div className="min-h-80 flex-1">
          <ReactFlow
            nodes={shown} edges={edges} nodeTypes={nodeTypes} onNodesChange={onNodesChange} onEdgesChange={onEdgesChange}
            onConnect={(c: Connection) => connect(c.source, c.target, c.sourceHandle)}
            onNodeClick={(_, node) => setSelected(node.id)} onPaneClick={() => setSelected(null)}
            onNodesDelete={() => setSelected(null)}
            onBeforeDelete={({ nodes: removed }) => Promise.resolve(!removed.some((node) => node.type === "trigger"))}
            forceColorMode={resolvedTheme === "dark" ? "dark" : "light"} fitView fitViewOptions={{ maxZoom: 1 }}
          >
            <Background />
            <Controls showInteractive={false} />
          </ReactFlow>
        </div>
        <aside aria-label="Step settings" className="w-full shrink-0 space-y-6 overflow-y-auto border-t bg-surface p-4 lg:w-80 lg:border-t-0 lg:border-l">
          {/* Everything the canvas can do is also here, so the builder works from the keyboard. */}
          <Field label="Step">
            <Select value={selected ?? ""} onChange={(event) => setSelected(event.target.value || null)}>
              <option value="">Select a step to edit</option>
              {nodes.map((node, index) => <option key={node.id} value={node.id}>{index + 1}. {titleOf(node.data.step)}</option>)}
            </Select>
          </Field>
          {step && (
            <>
              <StepEditor
                key={step.id} step={step}
                onChange={(next) => {
                  setNodes((all) => all.map((node) => (node.id === next.id ? { ...node, data: { step: next } } : node)));
                  setProblems((all) => all.filter((problem) => problem.node_id !== next.id));
                }}
              />
              <NextSteps step={step} nodes={nodes} edges={edges} onConnect={connect} />
              {step.type !== "trigger" && (
                <Button variant="danger" onClick={() => removeStep(step.id)}><Trash2 /> Remove step</Button>
              )}
            </>
          )}
        </aside>
      </div>
    </div>
  );
}

interface NextProps {
  step: GraphNode;
  nodes: CanvasNode[];
  edges: Edge[];
  onConnect: (source: string, target: string | null, branch: string | null) => void;
}

function NextSteps({ step, nodes, edges, onConnect }: NextProps) {
  const branches = step.type === "condition" ? (["yes", "no"] as const) : ([null] as const);
  return branches.map((branch) => {
    const target = edges.find((edge) => edge.source === step.id && (edge.sourceHandle ?? null) === branch)?.target ?? "";
    return (
      <Field key={branch ?? "next"} label={branch ? `If ${branch}, go to` : "Then go to"}>
        <Select value={target} onChange={(event) => onConnect(step.id, event.target.value || null, branch)}>
          <option value="">Nothing, finish here</option>
          {nodes.map((node, index) =>
            node.id === step.id || node.data.step.type === "trigger" ? null : (
              <option key={node.id} value={node.id}>{index + 1}. {titleOf(node.data.step)}</option>
            ),
          )}
        </Select>
      </Field>
    );
  });
}
