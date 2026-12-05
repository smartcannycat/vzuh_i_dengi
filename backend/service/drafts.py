"""Read a prepared plan and revise it against the original demand snapshot."""

from dataclasses import dataclass

from django.contrib.auth.base_user import AbstractBaseUser
from django.db import transaction
from django.utils import timezone

from backend.access import can_manage_branch
from backend.catalog.models import Branch, Dish, Workshop
from backend.orders import evaluate_orders
from backend.orders.models import RULES_VERSION, OptionResult
from backend.planning.models import DailyPlan, PlanCalculation
from backend.planning.publications import record_forecast_publication
from backend.planning.services import resolve_order_and_delivery_dates
from backend.service.confirmation import (
    OrderRejection,
    read_order,
    replace_draft,
    store_locked_draft,
)
from backend.service.screen_snapshot import screen_snapshot, screen_warnings
from backend.storage.models import DeliveryRouting, DraftCalculation, Order
from backend.storage.snapshots import restore_route


@dataclass
class PlanView:
    order: Order
    calculation: DraftCalculation
    windows: dict
    before: OptionResult | None = None


def _view(order: Order, *, missing: str = "plan_not_ready") -> PlanView:
    if order.daily_plan_id is None:
        raise OrderRejection("conflict", missing)
    try:
        calc = order.calculation
    except DraftCalculation.DoesNotExist as exc:
        raise OrderRejection("conflict", missing) from exc
    if calc.version != order.version or calc.pk != order.calculation_id:
        raise OrderRejection("conflict", "stale_assessment")
    windows = (
        DeliveryRouting.objects.filter(
            branch_id=order.branch_id, delivery_date=order.delivery_date
        )
        .values_list("submission_windows", flat=True)
        .first()
        or {}
    )
    return PlanView(
        order, calc, {key: windows.get(key) for key in calc.catalog["workshops"]}
    )


def read_plan(branch_id: str, actor: AbstractBaseUser) -> PlanView:
    if not can_manage_branch(actor, branch_id):
        raise OrderRejection("forbidden", "branch_access_denied")
    branch = Branch.objects.filter(code=branch_id, is_active=True).first()
    if branch is None:
        raise OrderRejection("not_found", "branch_not_found")
    today, delivery = resolve_order_and_delivery_dates(timezone.now(), branch.timezone)
    order = (
        Order.objects.select_related("calculation", "daily_plan__branch")
        .filter(
            branch_id=branch_id,
            order_date=today,
            delivery_date=delivery,
            daily_plan__isnull=False,
        )
        .first()
    )
    if order is None:
        raise OrderRejection("conflict", "plan_not_ready")
    return _view(order)


def read_plan_by_order(order_id: str, actor: AbstractBaseUser) -> PlanView:
    return _view(read_order(order_id, actor), missing="plan_snapshot_unavailable")


def popular_risks(result: OptionResult) -> dict[str, int | None]:
    return {
        sku: d["shortage_count"] for sku, d in result["dishes"].items() if d["popular"]
    }


def _display_catalog(calculation: PlanCalculation) -> dict:
    if "catalog" in calculation.inputs:
        return calculation.inputs["catalog"]
    request = calculation.inputs["request"]
    workshops = {dish["workshop"] for dish in request["dishes"]}
    labels = Dish.objects.in_bulk(
        [dish["sku"] for dish in request["dishes"]], field_name="sku_code"
    )
    workshop_labels = Workshop.objects.in_bulk(workshops, field_name="code")
    routes = calculation.inputs["sources"]["routes_by_sku"]
    return {
        "dishes": [
            {
                "sku": dish["sku"],
                "name": labels[dish["sku"]].name,
                "category": labels[dish["sku"]].subcat,
                "workshop_id": dish["workshop"],
                "popular": dish["popular"],
                "cost_is_estimated": routes[dish["sku"]]["cost_is_estimated"],
            }
            for dish in request["dishes"]
        ],
        "workshops": {code: workshop_labels[code].name for code in sorted(workshops)},
    }


@transaction.atomic
def publish_daily_calculation(calculation: PlanCalculation) -> Order:
    """Make the saved calculation available to the manager without replacing edits."""
    plan = (
        DailyPlan.objects.select_related("branch")
        .select_for_update(of=("self",))
        .get(pk=calculation.plan_id)
    )
    existing = (
        Order.objects.filter(daily_plan=plan).select_related("calculation").first()
    )
    if existing is not None:
        return _view(existing).order

    request = calculation.inputs["request"]
    evaluation = calculation.evaluation
    selected = evaluation["recommended_id"] or "balance"
    option = next(option for option in request["options"] if option["id"] == selected)
    current = evaluation["options"][selected]
    order = store_locked_draft(
        plan,
        calculation_id=str(calculation.pk),
        quantities=option["quantities"],
        popular_risk_cases=popular_risks(current),
        planned_routes=calculation.inputs["sources"]["routes_by_sku"],
    )
    DraftCalculation.objects.create(
        id=order.calculation_id,
        order=order,
        version=order.version,
        option_id=selected,
        inputs=request,
        catalog=_display_catalog(calculation),
        original=evaluation,
        current=current,
        screen_context=screen_snapshot(
            plan, order, request, calculation.inputs.get("events"), with_history=True
        ),
    )
    record_forecast_publication(order, plan.as_of, evaluation)
    return order


def stock_context(context: dict, overrides: dict) -> dict:
    return {**context, "opening_stock": {**context["opening_stock"], **overrides}}


def request_with_stock(request: dict, overrides: dict) -> dict:
    return {
        **request,
        "dishes": [
            {**dish, "opening_stock_units": overrides[dish["sku"]]}
            if dish["sku"] in overrides
            else dish
            for dish in request["dishes"]
        ],
    }


@transaction.atomic
def edit_plan(
    order_id: str,
    actor: AbstractBaseUser,
    *,
    version: int,
    option_id: str,
    quantities: dict[str, int],
    stock_overrides: dict[str, int | None] | None = None,
) -> PlanView:
    order = read_order(order_id, actor, lock=True)
    if order.confirmed_at is not None:
        raise OrderRejection("conflict", "order_confirmed")
    if order.version != version:
        raise OrderRejection("conflict", "stale_version")
    view = _view(order)
    calc = view.calculation
    if calc.original["rules_version"] != RULES_VERSION:
        raise OrderRejection("conflict", "stale_assessment")
    options = calc.inputs["options"]
    selected = next(o for o in options if o["id"] == option_id)
    stock_overrides = stock_overrides or {}
    unknown = sorted(
        (quantities.keys() | stock_overrides.keys()) - selected["quantities"].keys()
    )
    if unknown:
        raise OrderRejection("invalid", "unknown_sku", skus=tuple(unknown))
    base = order.quantities if option_id == calc.option_id else selected["quantities"]
    revised = {**base, **quantities}
    # Totals must round-trip losslessly through JavaScript number.
    adjusted = {
        sku: units
        for sku, units in (calc.stock_overrides | stock_overrides).items()
        if units is not None
    }
    if sum(revised.values()) + sum(adjusted.values()) > 2**53 - 1:
        raise OrderRejection("invalid", "invalid_quantity")
    candidate = {
        **request_with_stock(calc.inputs, adjusted),
        "options": [
            {**o, "quantities": revised} if o["id"] == option_id else o for o in options
        ],
    }
    result = evaluate_orders(candidate)["options"][option_id]
    # replace_draft locks the same row as confirmation and checks the version
    # again after calculation. Its lock is held until the snapshot is saved.
    view.order = replace_draft(
        order_id,
        actor,
        version=version,
        calculation_id=order.calculation_id,
        quantities=revised,
        popular_risk_cases=popular_risks(result),
        reviewed_routes={
            sku: restore_route(data) for sku, data in order.reviewed_routes.items()
        },
    )
    view.before = calc.current
    calc.last_edit = {
        "before_version": version,
        "before_result": calc.current,
        "stock_overrides": calc.stock_overrides,
        "before_warnings": screen_warnings(calc.original, calc.current),
    }
    calc.option_id = option_id
    calc.current = result
    calc.stock_overrides = adjusted
    calc.version = view.order.version
    calc.edited_by = actor
    calc.save(
        update_fields=[
            "option_id",
            "current",
            "version",
            "edited_by",
            "last_edit",
            "stock_overrides",
        ]
    )
    return view
