"use client";

import { AssigneeSelect } from "@/components/leads/lead-fields";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { useTenant } from "@/lib/data";
import { label } from "@/lib/format";
import {
  LEAD_SOURCES, LEAD_STATUSES, type ActionKind, type ActionNode, type ConditionField, type ConditionNode, type GraphNode,
  type MessageTemplate, type Operator, type Page, type Trigger, type TriggerNode, type WorkflowAction,
} from "@/lib/types";
import { ACTIONS, conditionFor, delayText, FIELDS, newAction, OPERATORS, operatorsFor, TRIGGERS } from "@/lib/workflow";

export function StepEditor({ step, onChange }: { step: GraphNode; onChange: (step: GraphNode) => void }) {
  if (step.type === "trigger") return <TriggerEditor step={step} onChange={onChange} />;
  if (step.type === "condition") return <ConditionEditor step={step} onChange={onChange} />;
  return <ActionEditor step={step} onChange={onChange} />;
}

function options<K extends string>(choices: Record<K, string>) {
  return (Object.entries(choices) as [K, string][]).map(([value, text]) => <option key={value} value={value}>{text}</option>);
}

const statusOptions = LEAD_STATUSES.map((status) => <option key={status} value={status}>{label(status)}</option>);

interface NumberProps {
  label: string;
  value: number;
  min: number;
  max: number;
  onChange: (value: number) => void;
}

function NumberField({ label: text, value, min, max, onChange }: NumberProps) {
  return (
    <Field label={text}>
      <Input
        type="number" min={min} max={max} value={value}
        onChange={(event) => onChange(Math.max(min, Math.min(max, Math.trunc(Number(event.target.value)) || min)))}
      />
    </Field>
  );
}

function TriggerEditor({ step, onChange }: { step: TriggerNode; onChange: (step: GraphNode) => void }) {
  return (
    <div className="space-y-4">
      <Field label="Start when">
        <Select value={step.trigger} onChange={(event) => onChange({ ...step, trigger: event.target.value as Trigger })}>
          {options(TRIGGERS)}
        </Select>
      </Field>
      {step.trigger === "keyword_detected" && (
        <Field label="Keywords" hint="One on each line">
          <Textarea
            // Uncontrolled, so that new lines are not removed while someone is typing.
            defaultValue={step.keywords?.join("\n")}
            onChange={(event) =>
              onChange({ ...step, keywords: event.target.value.split("\n").map((word) => word.trim()).filter(Boolean) })
            }
          />
        </Field>
      )}
      {step.trigger === "lead_status_changed" && (
        <Field label="New status">
          <Select
            value={step.to_status ?? ""}
            onChange={(event) => onChange({ ...step, to_status: (event.target.value || null) as TriggerNode["to_status"] })}
          >
            <option value="">Any status</option>
            {statusOptions}
          </Select>
        </Field>
      )}
      {step.trigger === "customer_inactive" && (
        <NumberField label="Hours without a reply" min={1} max={720} value={step.inactive_hours ?? 24} onChange={(inactive_hours) => onChange({ ...step, inactive_hours })} />
      )}
      {step.trigger === "appointment_approaching" && (
        <NumberField label="Hours before the appointment" min={1} max={168} value={step.hours_before ?? 24} onChange={(hours_before) => onChange({ ...step, hours_before })} />
      )}
      {step.trigger === "business_hours_changed" && (
        <Field label="Start when the business">
          <Select value={step.becomes ?? "open"} onChange={(event) => onChange({ ...step, becomes: event.target.value as "open" | "closed" })}>
            <option value="open">Opens</option>
            <option value="closed">Closes</option>
          </Select>
        </Field>
      )}
    </div>
  );
}

const VALUE_CHOICES: Partial<Record<ConditionField, readonly string[]>> = {
  language: ["en", "si", "ta", "mixed"],
  lead_status: LEAD_STATUSES,
  source: LEAD_SOURCES,
  consent: ["unknown", "inbound", "opted_in", "opted_out"],
};

function ConditionEditor({ step, onChange }: { step: ConditionNode; onChange: (step: GraphNode) => void }) {
  const { kind } = FIELDS[step.field];
  const choices = VALUE_CHOICES[step.field];
  const needsValue = !["is_true", "is_false", "is_set"].includes(step.operator);
  return (
    <div className="space-y-4">
      <Field label="Check">
        <Select value={step.field} onChange={(event) => onChange(conditionFor(step, event.target.value as ConditionField))}>
          {Object.entries(FIELDS).map(([value, field]) => <option key={value} value={value}>{field.text}</option>)}
        </Select>
      </Field>
      <Field label="Comparison">
        <Select value={step.operator} onChange={(event) => onChange({ ...step, operator: event.target.value as Operator })}>
          {operatorsFor(step.field).map((operator) => <option key={operator} value={operator}>{OPERATORS[operator]}</option>)}
        </Select>
      </Field>
      {needsValue && kind === "number" && (
        <NumberField label="Score" min={0} max={100} value={Number(step.value) || 0} onChange={(value) => onChange({ ...step, value })} />
      )}
      {needsValue && kind === "text" && step.field === "assigned_agent" && (
        <AssigneeSelect label="Team member" value={String(step.value ?? "") || null} onChange={(uid) => onChange({ ...step, value: uid ?? "" })} />
      )}
      {needsValue && kind === "text" && step.field !== "assigned_agent" && (
        <Field label="Value" hint={step.field === "product_interest" ? "The product's ID, from its address in Products" : undefined}>
          {choices ? (
            <Select value={String(step.value ?? "")} onChange={(event) => onChange({ ...step, value: event.target.value })}>
              <option value="">Select a value</option>
              {choices.map((choice) => <option key={choice} value={choice}>{label(choice)}</option>)}
            </Select>
          ) : (
            <Input value={String(step.value ?? "")} onChange={(event) => onChange({ ...step, value: event.target.value })} />
          )}
        </Field>
      )}
    </div>
  );
}

function ActionEditor({ step, onChange }: { step: ActionNode; onChange: (step: GraphNode) => void }) {
  const { action } = step;
  const set = (change: Partial<WorkflowAction>) => onChange({ ...step, action: { ...action, ...change } });
  return (
    <div className="space-y-4">
      <Field label="Action">
        <Select value={action.kind} onChange={(event) => onChange({ ...step, action: newAction(event.target.value as ActionKind) })}>
          {options(ACTIONS)}
        </Select>
      </Field>
      {action.kind === "send_message" && (
        <Field label="Message" hint="Sent only while the 24-hour window is open">
          <Textarea maxLength={4096} value={action.text ?? ""} onChange={(event) => set({ text: event.target.value })} />
        </Field>
      )}
      {(action.kind === "notify_staff" || action.kind === "create_task") && (
        <Field label="Text" hint="Only your team sees this">
          <Input maxLength={200} value={action.text ?? ""} onChange={(event) => set({ text: event.target.value })} />
        </Field>
      )}
      {action.kind === "send_template" && (
        <TemplateSelect value={action.template_id ?? ""} onChange={(template_id) => set({ template_id })} />
      )}
      {action.kind === "update_lead_status" && (
        <Field label="New status">
          <Select value={action.status} onChange={(event) => set({ status: event.target.value as WorkflowAction["status"] })}>{statusOptions}</Select>
        </Field>
      )}
      {action.kind === "add_tag" && (
        <Field label="Tag"><Input maxLength={40} value={action.tag ?? ""} onChange={(event) => set({ tag: event.target.value })} /></Field>
      )}
      {action.kind === "assign_agent" && (
        <AssigneeSelect label="Assign to" value={action.uid || null} onChange={(uid) => set({ uid: uid ?? "" })} />
      )}
      {action.kind === "schedule_followup" && <FollowupFields action={action} set={set} />}
      {action.kind === "generate_ai_reply" && (
        <p className="text-sm text-muted-foreground">The AI answers the customer&apos;s latest message, with the same checks as its other replies.</p>
      )}
    </div>
  );
}

function FollowupFields({ action, set }: { action: WorkflowAction; set: (change: Partial<WorkflowAction>) => void }) {
  const delay = action.delay_minutes ?? 120;
  const needsTemplate = delay >= 1440;
  const usesTemplate = action.template_id !== null && action.template_id !== undefined;
  return (
    <>
      <NumberField label="Wait, in minutes" min={5} max={43_200} value={delay} onChange={(delay_minutes) => set({ delay_minutes })} />
      <p className="text-sm text-muted-foreground">
        That is {delayText(delay)}. It is cancelled if the customer replies, buys or opts out first.
      </p>
      <Field label="Send" hint={needsTemplate ? "After 24 hours, WhatsApp accepts only approved templates." : undefined}>
        <Select
          value={usesTemplate ? "template" : "text"}
          onChange={(event) => set(event.target.value === "template" ? { text: null, template_id: "" } : { text: "", template_id: null })}
        >
          <option value="text" disabled={needsTemplate}>My own text</option>
          <option value="template">An approved template</option>
        </Select>
      </Field>
      {usesTemplate ? (
        <TemplateSelect value={action.template_id ?? ""} onChange={(template_id) => set({ template_id })} />
      ) : (
        <Field label="Message"><Textarea maxLength={4096} value={action.text ?? ""} onChange={(event) => set({ text: event.target.value })} /></Field>
      )}
      <label className="flex items-center gap-3 text-sm">
        <input
          type="checkbox" className="size-5 accent-[var(--primary)]" checked={action.only_interested ?? false}
          onChange={(event) => set({ only_interested: event.target.checked })}
        />
        Only for leads who have shown interest
      </label>
    </>
  );
}

function TemplateSelect({ value, onChange }: { value: string; onChange: (id: string) => void }) {
  const { data } = useTenant<Page<MessageTemplate>>("/templates");
  // An automation has nobody to fill in the blanks.
  const usable = data?.items.filter((t) => t.status === "approved" && t.variable_count === 0) ?? [];
  return (
    <Field label="Template" hint="Approved templates without variables">
      <Select value={value} onChange={(event) => onChange(event.target.value)}>
        <option value="">Select a template</option>
        {value && !usable.some((t) => t.id === value) && <option value={value}>Unavailable template</option>}
        {usable.map((t) => <option key={t.id} value={t.id}>{t.name} ({t.language})</option>)}
      </Select>
    </Field>
  );
}
