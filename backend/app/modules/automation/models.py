"""Workflow definitions. The shape matches React Flow's nodes and edges."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.modules.crm.models import LeadStatus
from app.platform.queue import Trigger
from app.platform.repository import TenantEntity


class Position(BaseModel):
    x: float = 0
    y: float = 0


class NodeBase(BaseModel):
    id: str = Field(min_length=1, max_length=60, pattern=r"^[A-Za-z0-9_-]+$")
    position: Position = Field(default_factory=Position)


# --- Trigger ---


class TriggerNode(NodeBase):
    type: Literal["trigger"] = "trigger"
    trigger: Trigger
    keywords: list[Annotated[str, Field(min_length=1, max_length=60)]] = Field(default_factory=list, max_length=30)
    to_status: LeadStatus | None = None
    inactive_hours: int = Field(24, ge=1, le=24 * 30)
    hours_before: int = Field(24, ge=1, le=24 * 7)
    becomes: Literal["open", "closed"] = "open"


# --- Conditions ---


class ConditionNode(NodeBase):
    type: Literal["condition"] = "condition"
    field: Literal[
        "language", "lead_score", "lead_status", "source", "ad_id", "product_interest", "business_open",
        "consent", "window_open", "assigned_agent", "is_first_message",
    ]
    operator: Literal["equals", "not_equals", "at_least", "at_most", "contains", "is_true", "is_false", "is_set"]
    value: str | int | None = None


# --- Actions ---


class SendMessage(BaseModel):
    kind: Literal["send_message"] = "send_message"
    text: str = Field(min_length=1, max_length=4096)


class SendTemplate(BaseModel):
    kind: Literal["send_template"] = "send_template"
    template_id: str = Field(min_length=1, max_length=100)


class GenerateReply(BaseModel):
    kind: Literal["generate_ai_reply"] = "generate_ai_reply"


class SetStatus(BaseModel):
    kind: Literal["update_lead_status"] = "update_lead_status"
    status: LeadStatus


class AddTag(BaseModel):
    kind: Literal["add_tag"] = "add_tag"
    tag: str = Field(min_length=1, max_length=40)


class AssignAgent(BaseModel):
    kind: Literal["assign_agent"] = "assign_agent"
    uid: str = Field(min_length=1, max_length=128)


class ScheduleFollowup(BaseModel):
    """Text works only inside the 24-hour window, so later follow-ups need a template."""

    kind: Literal["schedule_followup"] = "schedule_followup"
    delay_minutes: int = Field(ge=5, le=60 * 24 * 30)
    text: str | None = Field(None, max_length=4096)
    template_id: str | None = None
    only_interested: bool = False


class NotifyStaff(BaseModel):
    kind: Literal["notify_staff"] = "notify_staff"
    text: str = Field(min_length=1, max_length=200)


class CreateTask(BaseModel):
    kind: Literal["create_task"] = "create_task"
    text: str = Field(min_length=1, max_length=500)


class StopAutomation(BaseModel):
    kind: Literal["stop_automation"] = "stop_automation"


type Action = Annotated[
    SendMessage | SendTemplate | GenerateReply | SetStatus | AddTag | AssignAgent | ScheduleFollowup
    | NotifyStaff | CreateTask | StopAutomation,
    Field(discriminator="kind"),
]


class ActionNode(NodeBase):
    type: Literal["action"] = "action"
    action: Action


type Node = Annotated[TriggerNode | ConditionNode | ActionNode, Field(discriminator="type")]


class Edge(BaseModel):
    """`branch` is set only on edges that leave a condition."""

    source: str
    target: str
    branch: Literal["yes", "no"] | None = None


class Graph(BaseModel):
    nodes: list[Node] = Field(min_length=1, max_length=50)
    edges: list[Edge] = Field(default_factory=list, max_length=100)

    def trigger(self) -> TriggerNode:
        return next(n for n in self.nodes if isinstance(n, TriggerNode))


class Automation(TenantEntity):
    """Editing changes `draft`. Only publishing copies it to `live` and raises the version."""

    name: str
    status: Literal["draft", "active", "paused"] = "draft"
    draft: Graph
    live: Graph | None = None
    version: int = 0
    # Copied from the live graph for lookups.
    trigger: Trigger | None = None


class AutomationInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    draft: Graph


class AutomationVersion(TenantEntity):
    automation_id: str
    version: int
    graph: Graph
    published_by: str


class StepLog(BaseModel):
    node_id: str
    outcome: str
    at: datetime


class AutomationRun(TenantEntity):
    automation_id: str
    automation_name: str
    version: int
    event_type: Trigger
    lead_id: str | None = None
    conversation_id: str | None = None
    status: Literal["running", "completed", "failed", "cancelled"] = "running"
    # Bounded by the 50-node limit, so this list cannot grow without end.
    steps: list[StepLog] = Field(default_factory=list)
    error: str | None = None


class Appointment(TenantEntity):
    lead_id: str
    customer_id: str
    conversation_id: str | None = None
    title: str
    starts_at: datetime
    cancelled: bool = False


class AppointmentCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    starts_at: datetime


class GraphProblem(BaseModel):
    node_id: str | None = None
    message: str
