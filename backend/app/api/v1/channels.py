"""Integrations, message templates, analytics and campaigns."""

import csv
import io
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel

from app.api.deps import Cursor, Services, requires
from app.modules.analytics import AnalyticsReport
from app.modules.campaigns import CampaignRow, MarketingConnect, MarketingIntegration
from app.modules.crm.service import csv_safe
from app.modules.identity.models import Permission, TenantContext
from app.modules.messaging.models import MessageTemplate, NumberConnect, TemplateCreate, WhatsAppNumber
from app.platform.repository import ListPage

router = APIRouter(prefix="/businesses/{business_id}")

Integrator = Annotated[TenantContext, Depends(requires(Permission.INTEGRATIONS_MANAGE))]
Reader = Annotated[TenantContext, Depends(requires(Permission.CONVERSATIONS_READ))]
Analyst = Annotated[TenantContext, Depends(requires(Permission.ANALYTICS_READ))]


class Integrations(BaseModel):
    """Access tokens are write-only and never returned."""

    whatsapp_numbers: list[WhatsAppNumber]
    marketing: MarketingIntegration | None
    whatsapp_is_mock: bool
    ai_is_mock: bool
    marketing_is_mock: bool
    webhook_path: str = "/api/v1/webhooks/whatsapp"


class Synced(BaseModel):
    synced: int


@router.get("/integrations", tags=["integrations"])
def get_integrations(ctx: Integrator, c: Services) -> Integrations:
    return Integrations(
        whatsapp_numbers=c.channels.numbers.list(ctx.business_id, limit=100).items,
        marketing=c.campaigns.integration(ctx.business_id),
        whatsapp_is_mock=c.adapters.whatsapp.is_mock, ai_is_mock=c.adapters.chat_model.is_mock,
        marketing_is_mock=c.adapters.marketing.is_mock,
    )


@router.post("/integrations/whatsapp", status_code=status.HTTP_201_CREATED, tags=["integrations"])
def connect_whatsapp(request: NumberConnect, ctx: Integrator, c: Services) -> WhatsAppNumber:
    c.limiter.check(f"connect:{ctx.business_id}", 10)
    return c.channels.connect(ctx, request)


@router.delete(
    "/integrations/whatsapp/{phone_number_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["integrations"]
)
def disconnect_whatsapp(phone_number_id: str, ctx: Integrator, c: Services) -> None:
    c.channels.disconnect(ctx, phone_number_id)


@router.put("/integrations/marketing", tags=["integrations"])
def connect_marketing(request: MarketingConnect, ctx: Integrator, c: Services) -> MarketingIntegration:
    return c.campaigns.connect(ctx, request)


@router.delete("/integrations/marketing", status_code=status.HTTP_204_NO_CONTENT, tags=["integrations"])
def disconnect_marketing(ctx: Integrator, c: Services) -> None:
    c.campaigns.disconnect(ctx)


@router.get("/templates", tags=["templates"])
def list_templates(ctx: Reader, c: Services, cursor: Cursor = None) -> ListPage[MessageTemplate]:
    return c.channels.templates.list(ctx.business_id, limit=100, cursor=cursor)


@router.post("/templates", status_code=status.HTTP_201_CREATED, tags=["templates"])
def create_template(request: TemplateCreate, ctx: Integrator, c: Services) -> MessageTemplate:
    """Submit a template to Meta for approval."""
    return c.channels.create_template(ctx, request)


@router.post("/templates/sync/{phone_number_id}", tags=["templates"])
def sync_templates(phone_number_id: str, ctx: Integrator, c: Services) -> Synced:
    return Synced(synced=c.channels.sync_templates(ctx, phone_number_id))


@router.get("/analytics", tags=["analytics"])
def analytics(start: date, end: date, ctx: Analyst, c: Services) -> AnalyticsReport:
    return c.analytics.report(ctx.business_id, start, end)


@router.get("/analytics/export", tags=["analytics"])
def export_analytics(start: date, end: date, ctx: Analyst, c: Services) -> Response:
    report = c.analytics.report(ctx.business_id, start, end)
    metrics = sorted(report.totals)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["date", *metrics])
    for day in report.days:
        writer.writerow([day.date, *(day.counters.get(m, 0) for m in metrics)])
    return _csv(output.getvalue(), "analytics.csv")


@router.get("/campaigns", tags=["campaigns"])
def campaigns(start: date, end: date, ctx: Analyst, c: Services) -> list[CampaignRow]:
    """Performance by campaign. Null means that Meta has not supplied the figure."""
    return c.campaigns.report(ctx.business_id, start, end)


@router.get("/campaigns/export", tags=["campaigns"])
def export_campaigns(start: date, end: date, ctx: Analyst, c: Services) -> Response:
    output = io.StringIO()
    writer = csv.writer(output)
    columns = [name for name in CampaignRow.model_fields if name != "ad_ids"]
    writer.writerow(columns)
    for row in c.campaigns.report(ctx.business_id, start, end):
        writer.writerow([csv_safe(getattr(row, name)) for name in columns])
    return _csv(output.getvalue(), "campaigns.csv")


def _csv(content: str, filename: str) -> Response:
    return Response(
        "\ufeff" + content, media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
