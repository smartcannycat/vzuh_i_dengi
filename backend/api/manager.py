"""Manager HTTP operations over prepared calculation snapshots."""

from datetime import date

from django.http import HttpRequest
from django.middleware.csrf import get_token
from ninja import Router
from ninja.security import django_auth

from backend.access import can_view_analytics, can_view_branch_analytics
from backend.api.items import ItemAssessment, PreviousItem
from backend.api.order_dates import OrderDateList, get_order_dates
from backend.api.orders import ERRORS, RejectionResponse, order_response, rejection
from backend.api.orders import router as orders
from backend.api.plan_estimates import PlanEstimates
from backend.api.plans import (
    DemandFactorRequest,
    DemandFactorResponse,
    OrderScreenPatchResponse,
    OrderScreenResponse,
    PatchRequest,
    ScreenDish,
)
from backend.api.reconciliation import (
    BranchReconciliationResponse,
    OrderReconciliationResponse,
)
from backend.catalog.models import Branch
from backend.reporting.reconciliation import branch_report, order_report
from backend.service.confirmation import OrderRejection
from backend.service.demand_factors import add_demand_factor
from backend.service.drafts import (
    PlanView,
    edit_plan,
    read_plan,
    read_plan_by_order,
    request_with_stock,
    stock_context,
)
from backend.service.screen_snapshot import screen_snapshot, screen_warnings
from backend.storage.models import Order

branches = Router(auth=django_auth)
branches.get(
    "/{branch_id}/orders", response={200: OrderDateList, **ERRORS}, by_alias=True
)(get_order_dates)
REASONS = {
    "highest_margin": "Лучший результат после затрат при допустимом риске.",
    "lower_waste_cost": "При равном результате выбран вариант с меньшими списаниями.",
    "equivalent_options": "Несколько вариантов дают одинаковый результат.",
    "unknown_popular_risk": "Риск по ходовым блюдам неизвестен.",
    "no_popular_dishes": "Ходовые блюда не определены.",
    "no_eligible_option": "Нет варианта с допустимым риском по всем ходовым блюдам.",
    "missing_financial_data": "Для рекомендации не хватает финансовых данных.",
}


def present(view: PlanView) -> dict:
    calc = view.calculation
    original = calc.original
    context = calc.screen_context or screen_snapshot(
        view.order.daily_plan, view.order, calc.inputs
    )
    estimates = PlanEstimates(calc.inputs, context)
    stock = stock_context(context, calc.stock_overrides)
    revised = (
        PlanEstimates(request_with_stock(calc.inputs, calc.stock_overrides), stock)
        if calc.stock_overrides
        else estimates
    )
    current = revised.assessment(calc.current)
    can_edit = view.order.confirmed_at is None
    manual_factors = [
        {"factor_id": f"manager:{factor.pk}", **factor.payload, "impact_units": None}
        for factor in view.order.manager_factors.all()
    ]
    explanation = REASONS[original["reason_code"]]
    last_edit = None
    if calc.last_edit is not None:
        previous_stock = calc.last_edit.get("stock_overrides", {})
        before = (
            PlanEstimates(
                request_with_stock(calc.inputs, previous_stock),
                stock_context(context, previous_stock),
            )
            if previous_stock
            else estimates
        )
        old = before.assessment(calc.last_edit["before_result"])
        last_edit = {
            "before_version": calc.last_edit["before_version"],
            "before_assessment": old,
            "before_warnings": calc.last_edit["before_warnings"],
        }
        parts = []
        for label, field in (
            ("Выручка", "mean_revenue_rub"),
            ("После затрат", "mean_margin_rub"),
            ("Списания", "mean_waste_cost_rub"),
        ):
            left, right = getattr(old, field), getattr(current, field)
            if left != right:
                parts.append(
                    f"{label} {left or 'нет данных'} → {right or 'нет данных'} ₽."
                )
        for sku, count in current.shortages.items():
            if count != old.shortages[sku]:
                parts.append(
                    f"Нехватка {sku} — {old.shortages[sku]} → {count} "
                    f"из {original['scenario_count']}."
                )
        explanation = " ".join(parts) or "Оценка заказа не изменилась."
    return {
        "order": order_response(view.order, calc),
        "can_edit": can_edit,
        "demand_factors": (
            [*(context["demand_factors"] or []), *manual_factors]
            if manual_factors
            else context["demand_factors"]
        ),
        "as_of": view.order.daily_plan.as_of,
        "branch_name": context["branch_name"],
        "dishes": [
            ScreenDish(
                **{**dish, "category": dish.get("category")},
                demand_units_per_day=estimates.demand.get(dish["sku"]),
                available_stock_units=stock["opening_stock"].get(dish["sku"]),
                can_edit_stock=can_edit,
                stock_override_units=calc.stock_overrides.get(dish["sku"]),
                shelf_life_hours=estimates.shelf_life(estimates.dishes[dish["sku"]]),
            )
            for dish in calc.catalog["dishes"]
        ],
        "workshops": calc.catalog["workshops"],
        "submission_windows": view.windows,
        **{
            key: original[key]
            for key in (
                "data_version",
                "rules_version",
                "scenario_count",
                "max_shortages",
                "recommended_id",
                "equivalent_ids",
                "reason_code",
            )
        },
        "options": {
            o["id"]: {
                "quantities": o["quantities"],
                "assessment": estimates.assessment(original["options"][o["id"]]),
            }
            for o in calc.inputs["options"]
        },
        "option_id": calc.option_id,
        "assessment": current,
        "warnings": screen_warnings(original, calc.current),
        "explanation": explanation,
        "last_edit": last_edit,
        **{
            key: context[key]
            for key in (
                "data_mode",
                "delivery_times_by_workshop",
                "comparison_periods",
            )
        },
        "delivery_time": _common_delivery_time(
            view, context["delivery_times_by_workshop"]
        ),
    }


def _common_delivery_time(
    view: PlanView, by_workshop: dict[str, str | None]
) -> str | None:
    times = {
        by_workshop.get(dish["workshop"])
        for dish in view.calculation.inputs["dishes"]
        if view.order.quantities[dish["sku"]]
    }
    return next(iter(times)) if len(times) == 1 else None


@branches.get("/{branch_id}/plan", response={200: OrderScreenResponse, **ERRORS})
def get_plan(
    request: HttpRequest, branch_id: str
) -> tuple[int, OrderScreenResponse | RejectionResponse]:
    try:
        view = read_plan(branch_id, request.auth)
    except OrderRejection as exc:
        return rejection(exc)
    get_token(request)
    return 200, OrderScreenResponse(**present(view))


@orders.get("/{order_id}/plan", response={200: OrderScreenResponse, **ERRORS})
def get_saved_plan(
    request: HttpRequest, order_id: str
) -> tuple[int, OrderScreenResponse | RejectionResponse]:
    try:
        view = read_plan_by_order(order_id, request.auth)
    except OrderRejection as exc:
        return rejection(exc)
    get_token(request)
    return 200, OrderScreenResponse(**present(view))


@orders.patch("/{order_id}", response={200: OrderScreenPatchResponse, **ERRORS})
def patch_order(
    request: HttpRequest, order_id: str, body: PatchRequest
) -> tuple[int, OrderScreenPatchResponse | RejectionResponse]:
    try:
        view = edit_plan(order_id, request.auth, **body.model_dump())
    except OrderRejection as exc:
        return rejection(exc)
    plan = present(view)
    previous_stock = view.calculation.last_edit.get("stock_overrides", {})
    return 200, OrderScreenPatchResponse(
        **plan,
        before=plan["last_edit"]["before_assessment"],
        before_items={
            sku: PreviousItem(
                quantity=dish["metrics"]["quantity"],
                assessment=ItemAssessment.from_result(dish),
            )
            for sku, dish in view.before["dishes"].items()
            if (
                dish["metrics"]["quantity"] != view.order.quantities[sku]
                or previous_stock.get(sku) != view.calculation.stock_overrides.get(sku)
            )
        },
    )


@orders.post(
    "/{order_id}/demand-factors",
    response={200: DemandFactorResponse, 201: DemandFactorResponse, **ERRORS},
)
def save_demand_factor(request: HttpRequest, order_id: str, body: DemandFactorRequest):
    try:
        created, factor_id, view = add_demand_factor(
            order_id,
            request.auth,
            body.version,
            body.request_id,
            body.model_dump(mode="json", exclude={"request_id", "version"}),
        )
    except OrderRejection as exc:
        return rejection(exc)
    return 201 if created else 200, {"factor_id": factor_id, "plan": present(view)}


@orders.get(
    "/{order_id}/reconciliation",
    response={200: OrderReconciliationResponse, **ERRORS},
)
def get_order_reconciliation(request: HttpRequest, order_id: str):
    if not can_view_analytics(request.auth):
        return rejection(OrderRejection("forbidden", "branch_access_denied"))
    active_branches = Branch.objects.filter(is_active=True).values("code")
    order = Order.objects.filter(pk=order_id, branch_id__in=active_branches).first()
    if order is None:
        return rejection(OrderRejection("not_found", "order_not_found"))
    if order.confirmed_at is None:
        return rejection(OrderRejection("conflict", "order_not_confirmed"))
    return 200, order_report(order)


MAX_RECONCILIATION_DAYS = 366


@branches.get(
    "/{branch_id}/reconciliation",
    response={200: BranchReconciliationResponse, **ERRORS},
)
def get_branch_reconciliation(
    request: HttpRequest,
    branch_id: str,
    date_from: date,
    date_to: date,
    compare_from: date | None = None,
    compare_to: date | None = None,
):
    if not can_view_branch_analytics(request.auth, branch_id):
        return rejection(OrderRejection("forbidden", "branch_access_denied"))
    if date_from > date_to or (date_to - date_from).days >= MAX_RECONCILIATION_DAYS:
        return rejection(OrderRejection("invalid", "invalid_period"))
    comparison = None
    if compare_from is not None or compare_to is not None:
        if (
            compare_from is None
            or compare_to is None
            or compare_from > compare_to
            or (compare_to - compare_from).days >= MAX_RECONCILIATION_DAYS
        ):
            return rejection(OrderRejection("invalid", "invalid_comparison_period"))
        comparison = compare_from, compare_to
    report = branch_report(branch_id, (date_from, date_to), comparison)
    if report is None:
        return rejection(OrderRejection("not_found", "branch_not_found"))
    return 200, report
