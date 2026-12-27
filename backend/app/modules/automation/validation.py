"""Workflow checks that must pass before an automation can be published."""

from collections.abc import Callable

from app.modules.automation.models import (
    ActionNode,
    ConditionNode,
    Graph,
    GraphProblem,
    ScheduleFollowup,
    TriggerNode,
)
from app.modules.messaging.policy import SERVICE_WINDOW
from app.platform.queue import Trigger

type Report = Callable[[str, str | None], None]

_NUMERIC = {"lead_score"}
_BOOLEAN = {"business_open", "window_open", "is_first_message"}


def validate_graph(graph: Graph) -> list[GraphProblem]:
    problems: list[GraphProblem] = []
    nodes = {n.id: n for n in graph.nodes}

    def report(message: str, node_id: str | None) -> None:
        problems.append(GraphProblem(node_id=node_id, message=message))

    if len(nodes) != len(graph.nodes):
        report("Two steps have the same id", None)
    triggers = [n for n in graph.nodes if isinstance(n, TriggerNode)]
    if len(triggers) != 1:
        report("A workflow needs exactly one trigger", None)
    if not any(isinstance(n, ActionNode) for n in graph.nodes):
        report("Add at least one action", None)

    seen: set[tuple[str, str | None]] = set()
    for edge in graph.edges:
        source, target = nodes.get(edge.source), nodes.get(edge.target)
        if source is None or target is None:
            report("A connection points to a missing step", None)
            continue
        if isinstance(target, TriggerNode):
            report("Nothing can lead back to the trigger", target.id)
        if isinstance(source, ConditionNode) != (edge.branch is not None):
            report("Only connections from a condition have a Yes or No branch", source.id)
        if (edge.source, edge.branch) in seen:
            report("Each step can lead to only one next step per branch", source.id)
        seen.add((edge.source, edge.branch))

    for node in graph.nodes:
        if isinstance(node, TriggerNode) and node.trigger == Trigger.KEYWORD_DETECTED and not node.keywords:
            report("Add at least one keyword", node.id)
        elif isinstance(node, ConditionNode):
            _check_condition(node, report)
        elif isinstance(node, ActionNode) and isinstance(node.action, ScheduleFollowup):
            _check_followup(node.id, node.action, report)

    if not problems:
        _check_paths(graph, triggers[0].id, report)
    return problems


def _check_followup(node_id: str, action: ScheduleFollowup, report: Report) -> None:
    if bool(action.text) == bool(action.template_id):
        report("A follow-up needs either text or a template", node_id)
    elif action.text and action.delay_minutes * 60 >= SERVICE_WINDOW.total_seconds():
        report("Follow-ups after 24 hours must use an approved template", node_id)


def _check_condition(node: ConditionNode, report: Report) -> None:
    if node.field in _BOOLEAN:
        if node.operator not in ("is_true", "is_false"):
            report("This condition can only be true or false", node.id)
    elif node.operator in ("is_true", "is_false"):
        report("Choose how to compare this value", node.id)
    elif node.operator in ("at_least", "at_most"):
        if node.field not in _NUMERIC or not isinstance(node.value, int):
            report("This comparison needs a number", node.id)
    elif node.operator != "is_set" and node.value in (None, ""):
        report("Enter a value to compare with", node.id)


def _check_paths(graph: Graph, start: str, report: Report) -> None:
    """Every step must be reachable from the trigger, and no path may loop."""
    following: dict[str, list[str]] = {n.id: [] for n in graph.nodes}
    for edge in graph.edges:
        following[edge.source].append(edge.target)
    finished: dict[str, bool] = {}

    def loops(node_id: str) -> bool:
        if node_id in finished:
            return not finished[node_id]  # Unfinished means it is on the current path.
        finished[node_id] = False
        # Visit every branch before deciding: stopping early would report the rest as not connected.
        results = [loops(target) for target in following[node_id]]
        finished[node_id] = True
        return any(results)

    if loops(start):
        report("The workflow contains a loop", None)
    for node in graph.nodes:
        if node.id not in finished:
            report("This step is not connected to the trigger", node.id)
