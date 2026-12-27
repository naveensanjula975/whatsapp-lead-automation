"""Messaging policy, workflow validation and execution, and scheduled follow-ups."""

from dataclasses import replace
from datetime import timedelta

import pytest

from app.core.errors import InvalidInput, PolicyBlocked
from app.modules.automation.models import AutomationInput, Graph
from app.modules.automation.validation import validate_graph
from app.modules.crm.models import ConsentStatus, LeadStatus, LeadUpdate
from app.modules.messaging.models import (
    ConversationUpdate,
    MessageTemplate,
    Mode,
    Sender,
    TemplateContent,
    TemplateStatus,
    TextContent,
)
from app.modules.messaging.policy import SendContext, blocked_reason, is_opt_out
from app.platform.queue import DomainEvent, Trigger
from app.worker.handlers import run_task
from tests.conftest import START


def template(**changes):
    base = {
        "id": "t1", "business_id": "b", "name": "hello", "language": "en", "category": "UTILITY",
        "body": "Do you still need help?", "status": TemplateStatus.APPROVED, "waba_id": "1",
    }
    return MessageTemplate(**{**base, **changes})


OPEN = SendContext(
    now=START, sender=Sender.AUTOMATION, consent=ConsentStatus.INBOUND, mode=Mode.AI,
    last_inbound_at=START - timedelta(hours=1),
)
CLOSED = replace(OPEN, last_inbound_at=START - timedelta(hours=25))


@pytest.mark.parametrize(
    ("context", "reason"),
    [
        (OPEN, None),
        (CLOSED, "messaging_window_closed"),
        (replace(OPEN, last_inbound_at=None), "messaging_window_closed"),
        (replace(OPEN, last_inbound_at=START - timedelta(hours=23, minutes=59)), "messaging_window_closed"),
        (replace(OPEN, consent=ConsentStatus.OPTED_OUT), "customer_opted_out"),
        (replace(OPEN, consent=ConsentStatus.OPTED_OUT, is_opt_out_confirmation=True), None),
        (replace(OPEN, mode=Mode.HUMAN), "human_controlled"),
        (replace(OPEN, mode=Mode.ASSISTED), "human_controlled"),
        (replace(OPEN, mode=Mode.HUMAN, sender=Sender.AGENT), None),
        (replace(OPEN, automated_last_day=5), "automation_frequency_limit"),
        (replace(CLOSED, is_template=True, template=template()), None),
        (replace(CLOSED, is_template=True, template=template(status=TemplateStatus.PENDING)), "template_not_approved"),
        (replace(CLOSED, is_template=True, template=template(status=TemplateStatus.PAUSED)), "template_not_approved"),
        (replace(CLOSED, is_template=True, template=template(), consent=ConsentStatus.UNKNOWN), "consent_required"),
        (replace(OPEN, is_template=True, template=template(category="MARKETING")), "marketing_opt_in_required"),
        (
            replace(OPEN, is_template=True, template=template(category="MARKETING"), consent=ConsentStatus.OPTED_IN),
            None,
        ),
        (
            replace(OPEN, is_template=True, template=template(category="MARKETING"),
                    consent=ConsentStatus.OPTED_IN, marketing_last_week=2),
            "marketing_frequency_limit",
        ),
    ],
)
def test_send_policy(context, reason):
    assert blocked_reason(context) == reason


@pytest.mark.parametrize("text", ["STOP", " stop. ", "Unsubscribe", "නවත්වන්න", "நிறுத்து"])
def test_opt_out_phrases(text):
    assert is_opt_out(text)


@pytest.mark.parametrize("text", ["don't stop", "Where is the bus stop?", "Can I stop by today?"])
def test_opt_out_needs_the_whole_message(text):
    assert not is_opt_out(text)


def test_opt_out_is_confirmed_once_then_respected(world):
    business, ctx = world.business()
    world.receive("Hello")
    world.advance(minutes=1)
    world.receive("STOP")
    assert "unsubscribed" in world.outgoing(business.id)[-1].text
    count = len(world.whatsapp.sent)
    world.advance(minutes=1)
    world.receive("Hello again")
    conversation = world.conversation(business.id)
    with pytest.raises(PolicyBlocked):
        world.c.outbound.send(
            business, conversation, TextContent(text="Hi"), sender=Sender.AGENT, key="after-opt-out"
        )
    assert len(world.whatsapp.sent) == count
    world.advance(minutes=1)
    world.receive("START")
    assert world.c.crm.customers.list(business.id).items[0].consent == ConsentStatus.OPTED_IN


# --- Workflows ---


def workflow(nodes, edges, trigger=None):
    start = {"id": "start", "type": "trigger", "trigger": "message_received", **(trigger or {})}
    return AutomationInput.model_validate({"name": "Test", "draft": {"nodes": [start, *nodes], "edges": edges}})


def action(node_id, kind, **values):
    return {"id": node_id, "type": "action", "action": {"kind": kind, **values}}


def chain(*actions, trigger=None):
    ids = ["start", *(a["id"] for a in actions)]
    edges = [{"source": a, "target": b} for a, b in zip(ids, ids[1:], strict=False)]
    return workflow(list(actions), edges, trigger)


def publish(world, ctx, request):
    return world.c.automations.publish(ctx, world.c.automations.create(ctx, request).id)


def problems(request):
    return " ".join(p.message for p in validate_graph(request.draft))


def test_workflow_validation():
    tag = action("a", "add_tag", tag="x")
    assert validate_graph(chain(tag).draft) == []
    loop = workflow(
        [tag, action("b", "add_tag", tag="y")],
        [{"source": "start", "target": "a"}, {"source": "a", "target": "b"}, {"source": "b", "target": "a"}],
    )
    assert "loop" in problems(loop)
    loose = workflow([tag, action("b", "add_tag", tag="y")], [{"source": "start", "target": "a"}])
    assert "not connected" in problems(loose)
    assert "keyword" in problems(chain(tag, trigger={"trigger": "keyword_detected"}))
    late = action("a", "schedule_followup", delay_minutes=1440, text="Hello")
    assert "approved template" in problems(chain(late))
    assert "exactly one trigger" in problems(
        AutomationInput(name="x", draft=Graph.model_validate({"nodes": [tag], "edges": []}))
    )


def test_invalid_workflow_cannot_be_published(world):
    _, ctx = world.business()
    draft = world.c.automations.create(ctx, chain(action("a", "send_template", template_id="missing")))
    with pytest.raises(InvalidInput):
        world.c.automations.publish(ctx, draft.id)


def test_condition_branches_and_execution_log(world):
    business, ctx = world.business()
    condition = {
        "id": "check", "type": "condition", "field": "is_first_message", "operator": "is_true",
    }
    publish(world, ctx, workflow(
        [condition, action("first", "add_tag", tag="first"), action("later", "add_tag", tag="later")],
        [{"source": "start", "target": "check"}, {"source": "check", "target": "first", "branch": "yes"},
         {"source": "check", "target": "later", "branch": "no"}],
    ))
    world.receive("Hello")
    assert world.c.crm.leads.list(business.id).items[0].tags == ["first"]
    world.advance(minutes=1)
    world.receive("Hello again")
    assert world.c.crm.leads.list(business.id).items[0].tags == ["first", "later"]
    run = world.c.automations.runs.list(business.id).items[0]
    assert (run.status, run.version, len(run.steps)) == ("completed", 1, 2)


def test_same_event_runs_a_workflow_once(world):
    business, ctx = world.business()
    publish(world, ctx, chain(action("a", "send_message", text="Welcome")))
    world.update(ctx, ai={"enabled": False})
    world.receive("Hello")
    conversation = world.conversation(business.id)
    message_id = conversation.last_inbound_id
    event = DomainEvent(
        key=f"message:{message_id}", type=Trigger.MESSAGE_RECEIVED, business_id=business.id,
        conversation_id=conversation.id, message_id=message_id, lead_id=conversation.lead_id,
    )
    assert world.c.automations.dispatch(event) == 0
    assert len(world.whatsapp.sent) == 1


def test_workflows_that_trigger_each_other_stop(world):
    business, ctx = world.business()
    for source, target in (("qualified", "interested"), ("interested", "qualified")):
        publish(world, ctx, chain(
            action("a", "update_lead_status", status=target),
            trigger={"trigger": "lead_status_changed", "to_status": source},
        ))
    world.receive("Hello")
    lead = world.c.crm.leads.list(business.id).items[0]
    world.c.crm.update_lead(business.id, lead.id, "owner", LeadUpdate(status=LeadStatus.QUALIFIED))
    world.drain()  # Raises if the queue never settles.
    assert world.c.automations.runs.count(business.id) <= 3


def test_drafts_do_not_change_the_live_version(world):
    business, ctx = world.business()
    live = publish(world, ctx, chain(action("a", "add_tag", tag="live")))
    world.c.automations.save_draft(ctx, live.id, chain(action("a", "add_tag", tag="draft")))
    world.receive("Hello")
    assert world.c.crm.leads.list(business.id).items[0].tags == ["live"]


# --- Follow-ups ---


def followup_world(world, **followup):
    business, ctx = world.business()
    world.c.channels.templates.create(template(business_id=business.id))
    options = followup or {"delay_minutes": 120, "text": "Still interested?"}
    automation = publish(world, ctx, chain(action("a", "schedule_followup", **options)))
    world.receive("Hello")
    return business, ctx, automation


def run_due(world):
    run_task(world.c, "followups.due", {})
    world.drain()


def test_followup_is_sent_when_due_and_only_once(world):
    business, _, _ = followup_world(world)
    before = len(world.whatsapp.sent)
    world.advance(minutes=119)
    run_due(world)
    assert len(world.whatsapp.sent) == before
    world.advance(minutes=2)
    run_due(world)
    run_due(world)
    assert [c.text for _, c in world.whatsapp.sent[before:]] == ["Still interested?"]
    # Finished follow-ups hold customer data, so they get an expiry date.
    task = world.store.query("scheduled_tasks").items[0].data
    assert (task["status"], task["expires_at"] > world.now) == ("done", True)


def test_reply_cancels_and_replaces_followups(world):
    business, _, _ = followup_world(world)
    world.advance(minutes=60)
    world.receive("One more question")
    conversation = world.conversation(business.id)
    pending = world.c.scheduler.pending_for_conversation(business.id, conversation.id)
    assert [t.run_at for t in pending] == [world.now + timedelta(minutes=120)]


def cancel_by_opt_out(world, business, ctx):
    world.receive("STOP")


def cancel_by_conversion(world, business, ctx):
    lead = world.c.crm.leads.list(business.id).items[0]
    world.c.crm.update_lead(business.id, lead.id, "owner", LeadUpdate(status=LeadStatus.CONVERTED))
    world.drain()


def cancel_by_takeover(world, business, ctx):
    conversation = world.conversation(business.id)
    world.c.conversations.update(ctx, conversation.id, ConversationUpdate(mode=Mode.HUMAN))


def cancel_by_resolution(world, business, ctx):
    conversation = world.conversation(business.id)
    world.c.conversations.update(ctx, conversation.id, ConversationUpdate(status="resolved"))


def cancel_by_pausing(world, business, ctx):
    automation = world.c.automations.repo.list(business.id).items[0]
    world.c.automations.set_paused(ctx, automation.id, True)


@pytest.mark.parametrize(
    "cancel",
    [cancel_by_opt_out, cancel_by_conversion, cancel_by_takeover, cancel_by_resolution, cancel_by_pausing],
)
def test_followups_stop(world, cancel):
    business, ctx, _ = followup_world(world)
    world.advance(minutes=1)
    cancel(world, business, ctx)
    before = len(world.whatsapp.sent)
    world.advance(minutes=130)
    run_due(world)
    assert len(world.whatsapp.sent) == before


def test_late_followup_needs_a_template_that_is_still_approved(world):
    business, _, _ = followup_world(world, delay_minutes=1500, template_id="t1")
    before = len(world.whatsapp.sent)
    world.c.channels.templates.patch(business.id, "t1", {"status": TemplateStatus.PAUSED})
    world.advance(minutes=1501)
    run_due(world)
    assert len(world.whatsapp.sent) == before


def test_late_template_followup_is_sent(world):
    business, _, _ = followup_world(world, delay_minutes=1500, template_id="t1")
    world.advance(minutes=1501)
    run_due(world)
    assert isinstance(world.whatsapp.sent[-1][1], TemplateContent)
    assert world.outgoing(business.id)[-1].text == "Do you still need help?"


def test_daily_automation_limit(world):
    business, ctx, _ = followup_world(world)
    world.update(ctx, messaging={"max_automated_per_day": 0})
    before = len(world.whatsapp.sent)
    world.advance(minutes=121)
    run_due(world)
    assert len(world.whatsapp.sent) == before


def test_inactivity_trigger_runs_once(world):
    business, ctx = world.business()
    publish(world, ctx, chain(
        action("a", "add_tag", tag="quiet"), trigger={"trigger": "customer_inactive", "inactive_hours": 24}
    ))
    world.receive("Hello")
    world.c.automations.scan()
    world.drain()
    assert world.c.crm.leads.list(business.id).items[0].tags == []
    world.advance(hours=25)
    for _ in range(3):
        world.c.automations.scan()
        world.drain()
    assert world.c.crm.leads.list(business.id).items[0].tags == ["quiet"]
    assert world.c.automations.runs.count(business.id) == 1
