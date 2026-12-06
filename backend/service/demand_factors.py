"""Store a manager's demand observation and safely replay an interrupted write."""

from uuid import UUID

from django.contrib.auth.base_user import AbstractBaseUser
from django.db import transaction

from backend.service.confirmation import OrderRejection, read_order
from backend.service.drafts import PlanView, edit_plan, read_plan_by_order
from backend.storage.models import ManagerDemandFactor


@transaction.atomic
def add_demand_factor(
    order_id: str,
    actor: AbstractBaseUser,
    version: int,
    request_id: UUID,
    payload: dict,
) -> tuple[bool, str, PlanView]:
    order = read_order(order_id, actor, lock=True)
    view = read_plan_by_order(order_id, actor)
    previous = order.manager_factors.filter(request_id=request_id).first()
    if previous is not None:
        if (
            previous.author_id != actor.pk
            or previous.request_version != version
            or previous.payload != payload
        ):
            raise OrderRejection("conflict", "request_id_conflict")
        return False, f"manager:{previous.pk}", view

    if order.confirmed_at is not None:
        raise OrderRejection("conflict", "order_confirmed")
    if order.version != version:
        raise OrderRejection("conflict", "stale_version")
    if (
        not payload["start_date"]
        <= order.delivery_date.isoformat()
        <= payload["end_date"]
    ):
        raise OrderRejection("invalid", "invalid_factor_period")
    if payload["sku"] is not None and payload["sku"] not in order.quantities:
        raise OrderRejection("invalid", "unknown_sku", skus=(payload["sku"],))

    view = edit_plan(
        order_id,
        actor,
        version=version,
        option_id=view.calculation.option_id,
        quantities={},
    )
    saved = ManagerDemandFactor.objects.create(
        order=order,
        request_id=request_id,
        request_version=version,
        payload=payload,
        author=actor,
    )
    return True, f"manager:{saved.pk}", view
