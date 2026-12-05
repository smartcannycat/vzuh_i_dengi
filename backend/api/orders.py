from datetime import date, datetime
from typing import Annotated, Literal

from django.http import HttpRequest
from django.middleware.csrf import get_token
from ninja import Router, Schema
from ninja.security import django_auth
from pydantic import ConfigDict, Field

from backend.api.items import OrderItem, order_items
from backend.service.confirmation import OrderRejection, confirm_order, read_order
from backend.storage.models import DraftCalculation, Order

router = Router(auth=django_auth)


class ConfirmRequest(Schema):
    model_config = ConfigDict(extra="forbid")
    version: Annotated[int, Field(strict=True, ge=1)]
    reason: Annotated[str, Field(max_length=2000)] = ""
    unknown_risk_reason: Annotated[str, Field(max_length=2000)] = ""


class SubmissionResponse(Schema):
    submission_id: str
    workshop_id: str
    status: Literal["queued", "sending", "registered", "unknown", "failed"]
    document_ref: str | None
    document_number: str | None
    error_code: str | None


class OrderResponse(Schema):
    order_id: str
    branch_id: str
    version: int
    calculation_id: str
    order_date: date
    delivery_date: date
    timezone: str
    quantities: dict[str, int]
    items: list[OrderItem]
    status: Literal["draft", "confirmed"]
    confirmed_at: datetime | None
    submissions: list[SubmissionResponse]


class RejectionResponse(Schema):
    code: str
    skus: tuple[str, ...]
    workshop_id: str | None


ERRORS = {
    403: RejectionResponse,
    404: RejectionResponse,
    409: RejectionResponse,
    422: RejectionResponse,
}
HTTP_STATUS = {"forbidden": 403, "not_found": 404, "conflict": 409, "invalid": 422}


def order_response(order: Order, calc: DraftCalculation | None = None) -> OrderResponse:
    if calc is None:
        calc = getattr(order, "calculation", None)
    confirmed = order.confirmed_at is not None
    return OrderResponse(
        order_id=order.pk,
        branch_id=order.branch_id,
        version=order.version,
        calculation_id=order.calculation_id,
        order_date=order.order_date,
        delivery_date=order.delivery_date,
        timezone=order.timezone,
        quantities=order.quantities,
        items=order_items(order, calc),
        status="confirmed" if confirmed else "draft",
        confirmed_at=order.confirmed_at,
        submissions=[
            SubmissionResponse(
                submission_id=str(job.pk),
                workshop_id=job.workshop_id,
                status=job.status,
                document_ref=job.document_ref,
                document_number=job.document_number,
                error_code=job.error_code,
            )
            for job in order.submissions.order_by("workshop_id")
        ]
        if confirmed
        else [],
    )


def rejection(error: OrderRejection) -> tuple[int, RejectionResponse]:
    return HTTP_STATUS[error.kind], RejectionResponse(
        code=error.code,
        skus=error.skus,
        workshop_id=error.workshop_id,
    )


@router.get("/{order_id}", response={200: OrderResponse, **ERRORS})
def get_order(request: HttpRequest, order_id: str):
    try:
        order = read_order(order_id, request.auth)
    except OrderRejection as exc:
        return rejection(exc)
    get_token(request)
    return 200, order_response(order)


@router.post(
    "/{order_id}/confirm", response={200: OrderResponse, 202: OrderResponse, **ERRORS}
)
def confirm(request: HttpRequest, order_id: str, body: ConfirmRequest):
    try:
        order, created = confirm_order(
            order_id,
            request.auth,
            version=body.version,
            reason=body.reason,
            unknown_risk_reason=body.unknown_risk_reason,
        )
    except OrderRejection as exc:
        return rejection(exc)
    return (202 if created else 200), order_response(order)
