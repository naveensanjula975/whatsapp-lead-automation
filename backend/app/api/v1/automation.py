"""Automations and the knowledge base."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, UploadFile, status

from app.api.deps import Cursor, Services, requires
from app.modules.automation.models import Automation, AutomationInput, AutomationRun, AutomationVersion, GraphProblem
from app.modules.automation.validation import validate_graph
from app.modules.identity.models import Permission, TenantContext
from app.modules.knowledge.service import KnowledgeDocument, TextKnowledge, WebsiteKnowledge
from app.platform.repository import ListPage
from app.platform.store import Filter

router = APIRouter(prefix="/businesses/{business_id}")

Automator = Annotated[TenantContext, Depends(requires(Permission.AUTOMATIONS_MANAGE))]
Librarian = Annotated[TenantContext, Depends(requires(Permission.KNOWLEDGE_MANAGE))]


@router.get("/automations", tags=["automations"])
def list_automations(ctx: Automator, c: Services, cursor: Cursor = None) -> ListPage[Automation]:
    return c.automations.repo.list(ctx.business_id, cursor=cursor)


@router.post("/automations", status_code=status.HTTP_201_CREATED, tags=["automations"])
def create_automation(request: AutomationInput, ctx: Automator, c: Services) -> Automation:
    return c.automations.create(ctx, request)


@router.post("/automations/validate", tags=["automations"])
def validate(request: AutomationInput, ctx: Automator) -> list[GraphProblem]:
    return validate_graph(request.draft)


@router.get("/automations/{automation_id}", tags=["automations"])
def get_automation(automation_id: str, ctx: Automator, c: Services) -> Automation:
    return c.automations.repo.get(ctx.business_id, automation_id)


@router.put("/automations/{automation_id}", tags=["automations"])
def save_automation(automation_id: str, request: AutomationInput, ctx: Automator, c: Services) -> Automation:
    """Save the draft. The live version keeps running until the draft is published."""
    return c.automations.save_draft(ctx, automation_id, request)


@router.delete("/automations/{automation_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["automations"])
def delete_automation(automation_id: str, ctx: Automator, c: Services) -> None:
    c.automations.delete(ctx, automation_id)


@router.post("/automations/{automation_id}/publish", tags=["automations"])
def publish_automation(automation_id: str, ctx: Automator, c: Services) -> Automation:
    return c.automations.publish(ctx, automation_id)


@router.post("/automations/{automation_id}/pause", tags=["automations"])
def pause_automation(automation_id: str, ctx: Automator, c: Services) -> Automation:
    return c.automations.set_paused(ctx, automation_id, True)


@router.post("/automations/{automation_id}/resume", tags=["automations"])
def resume_automation(automation_id: str, ctx: Automator, c: Services) -> Automation:
    return c.automations.set_paused(ctx, automation_id, False)


@router.get("/automations/{automation_id}/versions", tags=["automations"])
def list_versions(
    automation_id: str, ctx: Automator, c: Services, cursor: Cursor = None
) -> ListPage[AutomationVersion]:
    return c.automations.versions.list(
        ctx.business_id, [Filter("automation_id", "==", automation_id)], cursor=cursor
    )


@router.get("/automation-runs", tags=["automations"])
def list_runs(
    ctx: Automator, c: Services, automation_id: Annotated[str | None, Query(max_length=60)] = None,
    cursor: Cursor = None,
) -> ListPage[AutomationRun]:
    conditions = [Filter("automation_id", "==", automation_id)] if automation_id else []
    return c.automations.runs.list(ctx.business_id, conditions, cursor=cursor)


@router.post("/automation-runs/{run_id}/cancel", status_code=status.HTTP_204_NO_CONTENT, tags=["automations"])
def cancel_run(run_id: str, ctx: Automator, c: Services) -> None:
    c.automations.cancel_run(ctx, run_id)


@router.get("/knowledge", tags=["knowledge"])
def list_knowledge(ctx: Librarian, c: Services, cursor: Cursor = None) -> ListPage[KnowledgeDocument]:
    return c.knowledge.list(ctx.business_id, cursor)


@router.post("/knowledge/text", status_code=status.HTTP_202_ACCEPTED, tags=["knowledge"])
def add_text(request: TextKnowledge, ctx: Librarian, c: Services) -> KnowledgeDocument:
    return c.knowledge.add_text(ctx, request)


@router.post("/knowledge/files", status_code=status.HTTP_202_ACCEPTED, tags=["knowledge"])
def add_file(file: UploadFile, ctx: Librarian, c: Services) -> KnowledgeDocument:
    c.limiter.check(f"upload:{ctx.uid}", 20)
    content = file.file.read(c.settings.max_upload_bytes + 1)
    return c.knowledge.add_file(ctx, file.filename or "", content, file.content_type or "")


@router.post("/knowledge/websites", status_code=status.HTTP_202_ACCEPTED, tags=["knowledge"])
def add_website(request: WebsiteKnowledge, ctx: Librarian, c: Services) -> KnowledgeDocument:
    c.limiter.check(f"website:{ctx.business_id}", 10)
    return c.knowledge.add_website(ctx, request)


@router.delete("/knowledge/{document_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["knowledge"])
def delete_knowledge(document_id: str, ctx: Librarian, c: Services) -> None:
    c.knowledge.delete(ctx, document_id)
