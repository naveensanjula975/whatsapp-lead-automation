"""Leads and customers."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Response, status

from app.api.deps import Cursor, Limit, Services, requires
from app.modules.automation.models import Appointment, AppointmentCreate
from app.modules.crm.models import (
    Activity,
    ConsentUpdate,
    Customer,
    CustomerUpdate,
    Lead,
    LeadCreate,
    LeadFilters,
    LeadUpdate,
    NoteCreate,
)
from app.modules.identity.models import Permission, TenantContext
from app.platform.repository import ListPage

router = APIRouter(prefix="/businesses/{business_id}")

LeadReader = Annotated[TenantContext, Depends(requires(Permission.LEADS_READ))]
LeadWriter = Annotated[TenantContext, Depends(requires(Permission.LEADS_WRITE))]
CustomerReader = Annotated[TenantContext, Depends(requires(Permission.CUSTOMERS_READ))]
CustomerWriter = Annotated[TenantContext, Depends(requires(Permission.CUSTOMERS_WRITE))]
Exporter = Annotated[TenantContext, Depends(requires(Permission.DATA_EXPORT))]


@router.get("/leads", tags=["leads"])
def list_leads(
    ctx: LeadReader, c: Services, filters: Annotated[LeadFilters, Depends()], limit: Limit = 50,
    cursor: Cursor = None,
) -> ListPage[Lead]:
    return c.crm.list_leads(ctx.business_id, filters, limit=limit, cursor=cursor)


@router.post("/leads", status_code=status.HTTP_201_CREATED, tags=["leads"])
def create_lead(request: LeadCreate, ctx: LeadWriter, c: Services) -> Lead:
    return c.crm.create_manual(c.businesses.get(ctx.business_id), ctx.uid, request)


@router.get("/leads/export", tags=["leads"])
def export_leads(ctx: Exporter, c: Services) -> Response:
    c.limiter.check(f"export:{ctx.uid}", 5)
    # The byte-order mark makes Excel read Sinhala and Tamil correctly.
    content = "\ufeff" + c.crm.export_leads(ctx.business_id, ctx.uid)
    return Response(
        content, media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="leads.csv"'},
    )


@router.get("/leads/{lead_id}", tags=["leads"])
def get_lead(lead_id: str, ctx: LeadReader, c: Services) -> Lead:
    return c.crm.leads.get(ctx.business_id, lead_id)


@router.patch("/leads/{lead_id}", tags=["leads"])
def update_lead(lead_id: str, request: LeadUpdate, ctx: LeadWriter, c: Services) -> Lead:
    if request.assigned_to:
        c.identity.require_member(ctx.business_id, request.assigned_to)
    return c.crm.update_lead(ctx.business_id, lead_id, ctx.uid, request)


@router.get("/leads/{lead_id}/activities", tags=["leads"])
def lead_activities(lead_id: str, ctx: LeadReader, c: Services, cursor: Cursor = None) -> ListPage[Activity]:
    return c.crm.timeline(ctx.business_id, lead_id, cursor)


@router.post("/leads/{lead_id}/notes", status_code=status.HTTP_201_CREATED, tags=["leads"])
def add_note(lead_id: str, request: NoteCreate, ctx: LeadWriter, c: Services) -> Activity:
    return c.crm.add_note(ctx.business_id, lead_id, ctx.uid, request.text)


@router.post("/leads/{lead_id}/appointments", status_code=status.HTTP_201_CREATED, tags=["leads"])
def add_appointment(lead_id: str, request: AppointmentCreate, ctx: LeadWriter, c: Services) -> Appointment:
    return c.automations.add_appointment(ctx, lead_id, request.title, request.starts_at)


@router.get("/customers", tags=["customers"])
def list_customers(
    ctx: CustomerReader, c: Services, search: Annotated[str | None, Query(max_length=100)] = None,
    limit: Limit = 50, cursor: Cursor = None,
) -> ListPage[Customer]:
    return c.crm.list_customers(ctx.business_id, search=search, limit=limit, cursor=cursor)


@router.get("/customers/{customer_id}", tags=["customers"])
def get_customer(customer_id: str, ctx: CustomerReader, c: Services) -> Customer:
    return c.crm.customers.get(ctx.business_id, customer_id)


@router.patch("/customers/{customer_id}", tags=["customers"])
def update_customer(
    customer_id: str, request: CustomerUpdate, ctx: CustomerWriter, c: Services
) -> Customer:
    return c.crm.update_customer(ctx.business_id, customer_id, request)


@router.put("/customers/{customer_id}/consent", tags=["customers"])
def set_consent(customer_id: str, request: ConsentUpdate, ctx: CustomerWriter, c: Services) -> Customer:
    """Record consent that was given outside WhatsApp. The source is kept as evidence."""
    return c.crm.set_consent(ctx.business_id, customer_id, request.status, request.source, ctx.uid)


@router.get("/customers/{customer_id}/export", tags=["customers"])
def export_customer(customer_id: str, ctx: Exporter, c: Services) -> dict[str, Any]:
    return c.privacy.export(ctx, customer_id)


@router.delete("/customers/{customer_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["customers"])
def delete_customer(
    customer_id: str, ctx: Annotated[TenantContext, Depends(requires(Permission.CUSTOMERS_DELETE))], c: Services
) -> None:
    """Permanently erase a customer and their conversations."""
    c.privacy.delete(ctx, customer_id)
