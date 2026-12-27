"""Workflow management and execution, follow-up delivery and time-based triggers."""

from datetime import datetime, timedelta
from typing import Any

from app.core.errors import AppError, Conflict, InvalidInput, NotFound, RetryableError
from app.core.logging import get_logger
from app.core.util import Clock, stable_id
from app.modules.audit import AuditLog
from app.modules.automation.models import (
    ActionNode,
    AddTag,
    Appointment,
    AssignAgent,
    Automation,
    AutomationInput,
    AutomationRun,
    AutomationVersion,
    ConditionNode,
    CreateTask,
    GenerateReply,
    Graph,
    GraphProblem,
    NotifyStaff,
    ScheduleFollowup,
    SendMessage,
    SendTemplate,
    SetStatus,
    StepLog,
    TriggerNode,
)
from app.modules.automation.scheduler import FollowupScheduler, ScheduledTask
from app.modules.automation.validation import validate_graph
from app.modules.billing.service import BillingService, Metric
from app.modules.businesses.models import Business
from app.modules.businesses.service import BusinessService
from app.modules.crm.models import Lead, LeadStatus
from app.modules.crm.scoring import Temperature
from app.modules.crm.service import CrmService
from app.modules.identity.models import TenantContext
from app.modules.identity.service import IdentityService
from app.modules.messaging.models import Content, Conversation, Mode, Sender, TemplateContent, TextContent
from app.modules.messaging.outbound import OutboundService
from app.modules.messaging.policy import window_open
from app.modules.notifications import NotificationService
from app.platform.cache import RateLimiter
from app.platform.queue import DomainEvent, EventPublisher, TaskQueue, Trigger
from app.platform.repository import TenantRepository, plain
from app.platform.store import DocumentStore, Filter, Transaction

log = get_logger("automation")
# An automation can cause an event that starts another one. This bounds the chain.
MAX_DEPTH = 3
MAX_RUNS_PER_LEAD_PER_HOUR = 20
_CLOSED = {LeadStatus.CONVERTED, LeadStatus.LOST}


class AutomationService:
    def __init__(
        self, store: DocumentStore, queue: TaskQueue, events: EventPublisher, businesses: BusinessService,
        crm: CrmService, outbound: OutboundService, scheduler: FollowupScheduler, identity: IdentityService,
        notifications: NotificationService, billing: BillingService, audit: AuditLog, limiter: RateLimiter,
        clock: Clock,
    ) -> None:
        self._store = store
        self._queue = queue
        self._events = events
        self._businesses = businesses
        self._crm = crm
        self._outbound = outbound
        self._scheduler = scheduler
        self._identity = identity
        self._notifications = notifications
        self._billing = billing
        self._audit = audit
        self._limiter = limiter
        self._now = clock
        self.repo = TenantRepository(store, Automation, "automations")
        self.versions = TenantRepository(store, AutomationVersion, "automation_versions")
        self.runs = TenantRepository(store, AutomationRun, "automation_runs")
        self.appointments = TenantRepository(store, Appointment, "appointments")

    # --- Management ---

    def create(self, ctx: TenantContext, request: AutomationInput) -> Automation:
        self._billing.require_capacity(ctx.business_id, Metric.AUTOMATIONS, self.repo.count(ctx.business_id))
        return self.repo.create(
            Automation(
                business_id=ctx.business_id, name=request.name, draft=request.draft, created_at=self._now()
            )
        )

    def save_draft(self, ctx: TenantContext, automation_id: str, request: AutomationInput) -> Automation:
        self.repo.patch(ctx.business_id, automation_id, {"name": request.name, "draft": request.draft})
        return self.repo.get(ctx.business_id, automation_id)

    def publish(self, ctx: TenantContext, automation_id: str) -> Automation:
        automation = self.repo.get(ctx.business_id, automation_id)
        problems = validate_graph(automation.draft)
        if not problems:
            problems = self._missing_references(ctx.business_id, automation.draft)
        if problems:
            raise InvalidInput(
                "Fix the workflow before publishing it", code="invalid_workflow",
                details=plain(problems),
            )
        version = automation.version + 1
        self.versions.create(
            AutomationVersion(
                id=f"{automation_id}_{version}", business_id=ctx.business_id, automation_id=automation_id,
                version=version, graph=automation.draft, published_by=ctx.uid, created_at=self._now(),
            )
        )
        self.repo.patch(
            ctx.business_id, automation_id,
            {
                "live": automation.draft, "version": version, "status": "active",
                "trigger": automation.draft.trigger().trigger,
            },
        )
        self._refresh_triggers(ctx.business_id)
        self._audit.record(ctx.business_id, ctx.uid, "automation.published", automation_id, {"version": version})
        return self.repo.get(ctx.business_id, automation_id)

    def _missing_references(self, business_id: str, graph: Graph) -> list[GraphProblem]:
        problems = []
        for node in graph.nodes:
            if not isinstance(node, ActionNode):
                continue
            template_id = getattr(node.action, "template_id", None)
            if template_id:
                template = self._store.get(f"businesses/{business_id}/message_templates/{template_id}")
                if not template:
                    problems.append(GraphProblem(node_id=node.id, message="This template no longer exists"))
                elif template.get("variable_count"):
                    problems.append(
                        GraphProblem(node_id=node.id, message="Automations can only use templates without variables")
                    )
            if isinstance(node.action, AssignAgent) and not self._identity.membership(business_id, node.action.uid):
                problems.append(GraphProblem(node_id=node.id, message="This person is no longer on the team"))
        return problems

    def set_paused(self, ctx: TenantContext, automation_id: str, paused: bool) -> Automation:
        automation = self.repo.get(ctx.business_id, automation_id)
        if automation.live is None:
            raise Conflict("Publish this automation first")
        self.repo.patch(ctx.business_id, automation_id, {"status": "paused" if paused else "active"})
        if paused:
            self._scheduler.cancel_for_automation(ctx.business_id, automation_id, "automation_paused")
        self._refresh_triggers(ctx.business_id)
        return self.repo.get(ctx.business_id, automation_id)

    def delete(self, ctx: TenantContext, automation_id: str) -> None:
        self.repo.get(ctx.business_id, automation_id)
        self._scheduler.cancel_for_automation(ctx.business_id, automation_id, "automation_deleted")
        self.repo.delete(ctx.business_id, automation_id)
        self._refresh_triggers(ctx.business_id)
        self._audit.record(ctx.business_id, ctx.uid, "automation.deleted", automation_id)

    def cancel_run(self, ctx: TenantContext, run_id: str) -> None:
        """Stop a run between steps and cancel the follow-ups it scheduled."""
        run = self.runs.get(ctx.business_id, run_id)
        if run.status == "running":
            self.runs.patch(ctx.business_id, run_id, {"status": "cancelled"})
        self._scheduler.cancel_for_run(ctx.business_id, run_id, "run_cancelled")

    def _active(self, business_id: str) -> list[Automation]:
        return self.repo.all(business_id, [Filter("status", "==", "active")])

    def _refresh_triggers(self, business_id: str) -> None:
        triggers = sorted({a.trigger.value for a in self._active(business_id) if a.trigger})
        self._businesses.patch(business_id, {"active_triggers": triggers})

    # --- Execution ---

    def dispatch(self, event: DomainEvent) -> int:
        """Start every active automation that matches the event. Returns how many ran."""
        if event.depth >= MAX_DEPTH:
            log.warning("automation_depth_exceeded", business_id=event.business_id, event_type=event.type.value)
            return 0
        business = self._businesses.get(event.business_id)
        if business.status != "active":
            return 0
        started = 0
        for automation in self._active(event.business_id):
            if automation.live and self._matches(automation.live.trigger(), event):
                started += self._start(business, automation, event)
        return started

    def _matches(self, trigger: TriggerNode, event: DomainEvent) -> bool:
        if event.data.get("automation_id") and trigger.id != event.data.get("trigger_node"):
            return False
        if trigger.trigger == Trigger.KEYWORD_DETECTED:
            if event.type != Trigger.MESSAGE_RECEIVED or not event.message_id:
                return False
            message = self._outbound.messages.find(event.business_id, event.message_id)
            text = message.text.lower() if message else ""
            return any(k.lower() in text for k in trigger.keywords)
        if trigger.trigger != event.type:
            return False
        if trigger.trigger == Trigger.LEAD_STATUS_CHANGED and trigger.to_status:
            return bool(event.data.get("to") == trigger.to_status.value)
        if trigger.trigger == Trigger.BUSINESS_HOURS_CHANGED:
            return bool(event.data.get("state") == trigger.becomes)
        return True

    def _start(self, business: Business, automation: Automation, event: DomainEvent) -> int:
        if event.data.get("automation_id") not in (None, automation.id):
            return 0  # Time-based events are aimed at one automation.
        run_id = stable_id("run", automation.id, event.key)
        path = self.runs.path(business.id, run_id)
        now = self._now()

        def claim(tx: Transaction) -> AutomationRun | None:
            """Create the run, or resume one that a retry left unfinished."""
            data = tx.get(path)
            if data:
                run = AutomationRun.model_validate(data)
                return run if run.status == "running" else None
            run = AutomationRun(
                id=run_id, business_id=business.id, automation_id=automation.id, automation_name=automation.name,
                version=automation.version, event_type=event.type, lead_id=event.lead_id,
                conversation_id=event.conversation_id, created_at=now, updated_at=now,
            )
            tx.set(path, plain(run))
            return run

        run = self._store.run_transaction(claim)
        if run is None:
            return 0
        try:
            if not run.steps:
                self._limiter.check(
                    f"automation:{business.id}:{event.lead_id or 'none'}", MAX_RUNS_PER_LEAD_PER_HOUR, 3600
                )
            self._walk(business, automation, run, event)
        except RetryableError:
            raise
        except AppError as exc:
            self.runs.patch(business.id, run_id, {"status": "failed", "error": exc.message[:300]})
        return 1

    def _walk(self, business: Business, automation: Automation, run: AutomationRun, event: DomainEvent) -> None:
        graph = automation.live
        if graph is None:
            return
        nodes = {n.id: n for n in graph.nodes}
        done = {s.node_id: s.outcome for s in run.steps}
        steps = list(run.steps)
        visited: set[str] = set()
        current: str | None = self._next(graph, graph.trigger().id, None)
        while current:
            # Publishing rejects loops. This guard also protects against edited data.
            if current in visited:
                raise Conflict("The workflow contains a loop")
            visited.add(current)
            node = nodes[current]
            branch = None
            if current in done:
                outcome = done[current]
            else:
                if self.runs.get(business.id, run.id).status != "running":
                    return
                if isinstance(node, ConditionNode):
                    outcome = "yes" if self._evaluate(node, business, event) else "no"
                elif isinstance(node, ActionNode):
                    outcome = self._act(node, business, automation, run, event)
                else:
                    raise Conflict("The workflow is not valid")
                steps.append(StepLog(node_id=current, outcome=outcome, at=self._now()))
                self.runs.patch(business.id, run.id, {"steps": steps})
            if isinstance(node, ConditionNode):
                branch = outcome
            if outcome == "stopped":
                break
            current = self._next(graph, current, branch)
        self.runs.patch(business.id, run.id, {"status": "completed"})

    @staticmethod
    def _next(graph: Graph, source: str, branch: str | None) -> str | None:
        return next((e.target for e in graph.edges if e.source == source and e.branch == branch), None)

    def _lead(self, event: DomainEvent) -> Lead | None:
        return self._crm.leads.find(event.business_id, event.lead_id) if event.lead_id else None

    def _conversation(self, event: DomainEvent) -> Conversation | None:
        if not event.conversation_id:
            return None
        return self._outbound.conversations.find(event.business_id, event.conversation_id)

    def _evaluate(self, node: ConditionNode, business: Business, event: DomainEvent) -> bool:
        actual = self._value(node.field, business, event)
        expected = node.value
        match node.operator:
            case "is_true":
                return actual is True
            case "is_false":
                return actual is not True
            case "is_set":
                return actual not in (None, "", [])
            case "at_least":
                return isinstance(actual, int) and isinstance(expected, int) and actual >= expected
            case "at_most":
                return isinstance(actual, int) and isinstance(expected, int) and actual <= expected
            case "contains":
                return actual is not None and str(expected) in actual
            case "equals":
                return str(actual) == str(expected)
            case "not_equals":
                return str(actual) != str(expected)

    def _value(self, field: str, business: Business, event: DomainEvent) -> Any:
        now = self._now()
        if field == "business_open":
            return business.is_open(now)
        lead, conversation = self._lead(event), self._conversation(event)
        if field == "window_open":
            return bool(conversation and window_open(conversation.last_inbound_at, now))
        if field == "is_first_message":
            return bool(conversation and event.message_id and conversation.first_inbound_id == event.message_id)
        if field in ("language", "consent"):
            customer = self._crm.customers.find(business.id, event.customer_id) if event.customer_id else None
            value = getattr(customer, field, None)
            return plain(value)
        if lead is None:
            return None
        return {
            "lead_score": lead.score, "lead_status": lead.status.value, "source": lead.source.value,
            "ad_id": lead.ad_id, "product_interest": lead.interested_products, "assigned_agent": lead.assigned_to,
        }[field]

    def _act(
        self, node: ActionNode, business: Business, automation: Automation, run: AutomationRun, event: DomainEvent
    ) -> str:
        """Run one action. Every action is keyed by run and step, so a retry repeats nothing."""
        action = node.action
        key = f"{run.id}:{node.id}"
        lead, conversation = self._lead(event), self._conversation(event)
        match action:
            case SendMessage(text=text):
                return self._send(business, conversation, TextContent(text=text), key)
            case SendTemplate(template_id=template_id):
                return self._send(business, conversation, TemplateContent(template_id=template_id), key)
            case GenerateReply():
                if not conversation or not event.message_id:
                    return "skipped: no message to answer"
                self._queue.enqueue(
                    "ai.reply",
                    {
                        "business_id": business.id, "conversation_id": conversation.id,
                        "message_id": event.message_id,
                    },
                )
                return "queued"
            case SetStatus(status=status):
                if not lead:
                    return "skipped: no lead"
                self._crm.change_status(business.id, lead.id, status, "automation", depth=event.depth + 1)
                return "done"
            case AddTag(tag=tag):
                if not lead:
                    return "skipped: no lead"
                self._crm.add_tag(business.id, lead.id, tag)
                return "done"
            case AssignAgent(uid=uid):
                if not lead or not self._identity.membership(business.id, uid):
                    return "skipped: agent not available"
                self._crm.leads.patch(business.id, lead.id, {"assigned_to": uid})
                if conversation:
                    self._outbound.conversations.patch(business.id, conversation.id, {"assigned_to": uid})
                return "done"
            case ScheduleFollowup():
                if not conversation:
                    return "skipped: no conversation"
                self._scheduler.schedule(
                    ScheduledTask(
                        business_id=business.id, conversation_id=conversation.id,
                        customer_id=conversation.customer_id, lead_id=event.lead_id,
                        automation_id=automation.id, run_id=run.id,
                        run_at=self._now() + timedelta(minutes=action.delay_minutes),
                        anchor_at=conversation.last_inbound_at, text=action.text, template_id=action.template_id,
                        only_interested=action.only_interested,
                    ),
                    key,
                )
                return "scheduled"
            case NotifyStaff(text=text):
                self._notifications.notify(
                    business.id, "automation", text, key=key,
                    link=f"/app/conversations?id={conversation.id}" if conversation else None,
                )
                return "done"
            case CreateTask(text=text):
                if not lead:
                    return "skipped: no lead"
                self._crm.log(business.id, lead.id, "task", text, "automation", key=key)
                return "done"
            case _:
                return "stopped"

    def _send(self, business: Business, conversation: Conversation | None, content: Content, key: str) -> str:
        if not conversation:
            return "skipped: no conversation"
        try:
            self._outbound.send(business, conversation, content, sender=Sender.AUTOMATION, key=key)
        except AppError as exc:
            # A blocked message is a normal result, so the rest of the workflow still runs.
            return f"skipped: {exc.message}"
        return "queued"

    # --- Follow-ups ---

    def run_followup(self, task_id: str) -> str:
        """Check everything again at the moment of sending, then send or skip."""
        task = self._scheduler.claim(task_id)
        if not task:
            return "not_due"
        try:
            reason = self._followup_blocker(task)
            if not reason:
                business = self._businesses.get(task.business_id)
                conversation = self._outbound.conversations.get(task.business_id, task.conversation_id)
                content: Content = (
                    TemplateContent(template_id=task.template_id) if task.template_id
                    else TextContent(text=task.text or "")
                )
                self._outbound.send(
                    business, conversation, content, sender=Sender.AUTOMATION, key=f"followup:{task.id}"
                )
        except AppError as exc:
            details = exc.details if isinstance(exc.details, dict) else {}
            reason = str(details.get("reason", exc.code))
        self._scheduler.finish(task.id, "skipped" if reason else "done", reason or "queued")
        return reason or "queued"

    def _followup_blocker(self, task: ScheduledTask) -> str | None:
        """Checks beyond the send policy, which covers consent, window, template and frequency."""
        if self._businesses.get(task.business_id).status != "active":
            return "business_suspended"
        conversation = self._outbound.conversations.get(task.business_id, task.conversation_id)
        if conversation.status == "resolved":
            return "conversation_resolved"
        if conversation.mode != Mode.AI:
            return "human_controlled"
        if task.anchor_at and conversation.last_inbound_at and conversation.last_inbound_at > task.anchor_at:
            return "customer_replied"
        lead = self._crm.leads.find(task.business_id, task.lead_id) if task.lead_id else None
        if lead and lead.status in _CLOSED:
            return f"lead_{lead.status.value}"
        if task.only_interested and (not lead or lead.temperature == Temperature.COLD):
            return "not_interested"
        return None

    # --- Time-based triggers, run every few minutes ---

    def scan(self) -> None:
        for business in self._businesses.with_trigger(Trigger.BUSINESS_HOURS_CHANGED.value):
            self._scan_hours(business)
        for trigger, scan in (
            (Trigger.CUSTOMER_INACTIVE, self._scan_inactive),
            (Trigger.APPOINTMENT_APPROACHING, self._scan_appointments),
        ):
            for business in self._businesses.with_trigger(trigger.value):
                for automation in self._active(business.id):
                    if automation.trigger == trigger and automation.live:
                        scan(business, automation, automation.live.trigger())

    def _scan_hours(self, business: Business) -> None:
        is_open = business.is_open(self._now())
        if business.was_open == is_open:
            return
        self._businesses.patch(business.id, {"was_open": is_open})
        if business.was_open is None:
            return  # First observation: nothing has changed yet.
        self._events.publish(
            DomainEvent(
                type=Trigger.BUSINESS_HOURS_CHANGED, business_id=business.id,
                data={"state": "open" if is_open else "closed"},
            )
        )

    def _scan_inactive(self, business: Business, automation: Automation, trigger: TriggerNode) -> None:
        cutoff = self._now() - timedelta(hours=trigger.inactive_hours)
        # Look back one day only, so publishing a workflow does not wake old conversations.
        page = self._outbound.conversations.list(
            business.id,
            [
                Filter("status", "==", "open"), Filter("last_inbound_at", "<=", cutoff),
                Filter("last_inbound_at", ">", cutoff - timedelta(days=1)),
            ],
            order_by="last_inbound_at", limit=200,
        )
        for conversation in page.items:
            self._publish_timed(
                automation, trigger, f"inactive:{conversation.last_inbound_id}", business.id,
                lead_id=conversation.lead_id, customer_id=conversation.customer_id, conversation_id=conversation.id,
            )

    def _scan_appointments(self, business: Business, automation: Automation, trigger: TriggerNode) -> None:
        now = self._now()
        page = self.appointments.list(
            business.id,
            [
                Filter("cancelled", "==", False), Filter("starts_at", ">", now),
                Filter("starts_at", "<=", now + timedelta(hours=trigger.hours_before)),
            ],
            order_by="starts_at", descending=False, limit=200,
        )
        for item in page.items:
            self._publish_timed(
                automation, trigger, f"appointment:{item.id}:{item.starts_at.isoformat()}", business.id,
                lead_id=item.lead_id, customer_id=item.customer_id, conversation_id=item.conversation_id,
            )

    def _publish_timed(
        self, automation: Automation, trigger: TriggerNode, key: str, business_id: str, **reference: Any
    ) -> None:
        """Scans see the same item again and again; the stable key makes it run only once."""
        if self.runs.find(business_id, stable_id("run", automation.id, key)):
            return
        self._events.publish(
            DomainEvent(
                key=key, type=trigger.trigger, business_id=business_id,
                data={"automation_id": automation.id, "trigger_node": trigger.id}, **reference,
            )
        )

    def add_appointment(self, ctx: TenantContext, lead_id: str, title: str, starts_at: datetime) -> Appointment:
        lead = self._crm.leads.find(ctx.business_id, lead_id)
        if not lead:
            raise NotFound("Lead not found")
        if starts_at.tzinfo is None or starts_at <= self._now():
            raise InvalidInput("Choose a future time that includes its timezone")
        return self.appointments.create(
            Appointment(
                business_id=ctx.business_id, lead_id=lead_id, customer_id=lead.customer_id,
                conversation_id=lead.conversation_id, title=title, starts_at=starts_at, created_at=self._now(),
            )
        )
