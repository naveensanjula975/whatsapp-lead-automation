"use client";

import { Handle, Position, type NodeProps } from "@xyflow/react";
import { AlertTriangle, GitBranch, Play, Zap } from "lucide-react";

import { describe, titleOf, type CanvasNode } from "@/lib/workflow";
import { cn } from "@/lib/utils";

const KINDS = {
  trigger: { icon: Zap, text: "When" },
  condition: { icon: GitBranch, text: "If" },
  action: { icon: Play, text: "Do" },
};

export function StepNode({ data, selected }: NodeProps<CanvasNode>) {
  const { step, problem } = data;
  const { icon: Icon, text } = KINDS[step.type];
  const detail = describe(step);
  return (
    <div
      className={cn(
        "w-60 rounded-md border bg-surface px-3 py-2.5 text-sm",
        selected ? "border-ring outline-2 outline-ring" : "border-control",
        problem && "border-danger",
      )}
    >
      {step.type !== "trigger" && <Handle type="target" position={Position.Top} className="!size-3 !bg-control" />}
      <p className="flex items-center gap-1.5 text-xs text-muted-foreground"><Icon aria-hidden className="size-3.5" /> {text}</p>
      <p className="font-medium">{titleOf(step)}</p>
      {detail && <p className="line-clamp-2 text-muted-foreground">{detail}</p>}
      {problem && (
        <p className="mt-1 flex items-start gap-1 text-xs text-danger">
          <AlertTriangle aria-hidden className="size-3.5 shrink-0" /> {problem}
        </p>
      )}
      {step.type === "condition" ? (
        <>
          <Handle id="yes" type="source" position={Position.Bottom} style={{ left: "25%" }} className="!size-3 !bg-control" />
          <Handle id="no" type="source" position={Position.Bottom} style={{ left: "75%" }} className="!size-3 !bg-control" />
          <p aria-hidden className="mt-1 flex justify-around text-xs text-muted-foreground"><span>Yes</span><span>No</span></p>
        </>
      ) : (
        <Handle type="source" position={Position.Bottom} className="!size-3 !bg-control" />
      )}
    </div>
  );
}
