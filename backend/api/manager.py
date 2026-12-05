"""Manager HTTP operations over prepared calculation snapshots."""

from django.http import HttpRequest
from django.middleware.csrf import get_token
from ninja import Router
from ninja.security import django_auth

from backend.api.items import ItemAssessment, PreviousItem
from backend.api.orders import ERRORS, RejectionResponse, order_response, rejection
from backend.api.orders import router as orders
from backend.api.plans import Assessment, PatchRequest, PatchResponse, PlanResponse
from backend.service.confirmation import OrderRejection
from backend.service.drafts import PlanView, edit_plan, read_plan

branches = Router(auth=django_auth)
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
    current = Assessment.from_result(calc.current)
    explanation = REASONS[original["reason_code"]]
    if view.before is not None:
        old = Assessment.from_result(view.before)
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
        "as_of": view.order.daily_plan.as_of,
        "branch_name": view.order.daily_plan.branch.name,
        **calc.catalog,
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
                "warnings",
            )
        },
        "options": {
            o["id"]: {
                "quantities": o["quantities"],
                "assessment": Assessment.from_result(original["options"][o["id"]]),
            }
            for o in calc.inputs["options"]
        },
        "option_id": calc.option_id,
        "assessment": current,
        "explanation": explanation,
    }


@branches.get("/{branch_id}/plan", response={200: PlanResponse, **ERRORS})
def get_plan(
    request: HttpRequest, branch_id: str
) -> tuple[int, PlanResponse | RejectionResponse]:
    try:
        view = read_plan(branch_id, request.auth)
    except OrderRejection as exc:
        return rejection(exc)
    get_token(request)
    return 200, PlanResponse(**present(view))


@orders.patch("/{order_id}", response={200: PatchResponse, **ERRORS})
def patch_order(
    request: HttpRequest, order_id: str, body: PatchRequest
) -> tuple[int, PatchResponse | RejectionResponse]:
    try:
        view = edit_plan(order_id, request.auth, **body.model_dump())
    except OrderRejection as exc:
        return rejection(exc)
    return 200, PatchResponse(
        **present(view),
        before=Assessment.from_result(view.before),
        before_items={
            sku: PreviousItem(
                quantity=dish["metrics"]["quantity"],
                assessment=ItemAssessment.from_result(dish),
            )
            for sku, dish in view.before["dishes"].items()
            if dish["metrics"]["quantity"] != view.order.quantities[sku]
        },
    )
