"""Prepare and freeze one calculation for each daily plan."""

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime, time
from typing import Any

from django.db import transaction
from django.db.models import Q

from backend.adapters.forecast import ExternalForecast, fetch_branch_forecast
from backend.catalog.models import DishRoute
from backend.orders import evaluate_orders
from backend.orders.models import MARKDOWN_AT, RULES_VERSION, Dish, Request
from backend.orders.options import (
    BALANCE_PERCENTILE,
    RESERVE_PERCENTILE,
    STRATEGY_VERSION,
    generate_options,
)
from backend.storage.models import DeliveryRouting

from .models import BranchOrderProfile, DailyPlan, PlanCalculation, PlanningEvent
from .scenarios import build_demand_scenarios
from .services import EnsureDailyPlanResult, prepare_daily_plans


class CalculationUnavailable(ValueError):
    """The daily calculation can be retried after its inputs are supplied."""


@dataclass(frozen=True)
class DailyCalculationResult:
    daily_plan: EnsureDailyPlanResult
    calculation: PlanCalculation | None
    issue: str | None = None


def _hhmm(value: time) -> str:
    if value.tzinfo is not None or value.second or value.microsecond:
        raise CalculationUnavailable("invalid_order_profile")
    return value.isoformat(timespec="minutes")


def _trading_intervals(
    profile: BranchOrderProfile, skus: list[str], arrivals: dict[str, str]
) -> tuple[str, str, dict[str, str], list[str]]:
    opens_at, closes_at = _hhmm(profile.opens_at), _hhmm(profile.closes_at)
    if not opens_at < MARKDOWN_AT < closes_at:
        raise CalculationUnavailable("invalid_order_profile")

    overrides = profile.expiry_by_sku
    if not isinstance(overrides, dict):
        raise CalculationUnavailable("invalid_order_profile")
    expiries = {}
    default_expiry = _hhmm(profile.default_expires_at)
    if not opens_at < default_expiry <= closes_at:
        raise CalculationUnavailable("invalid_order_profile")
    for sku in skus:
        override = overrides.get(sku, default_expiry)
        try:
            expiry = _hhmm(time.fromisoformat(override))
        except (TypeError, ValueError) as exc:
            raise CalculationUnavailable("invalid_order_profile") from exc
        if not opens_at < expiry <= closes_at:
            raise CalculationUnavailable("invalid_order_profile")
        expiries[sku] = expiry

    boundaries = {opens_at, *expiries.values(), *arrivals.values()}
    boundaries.update(f"{hour:02d}:00" for hour in range(24))
    intervals = sorted(at for at in boundaries if opens_at <= at < closes_at)
    return opens_at, closes_at, expiries, intervals


def _known_events(plan: DailyPlan) -> list[dict[str, Any]]:
    versions = (
        PlanningEvent.objects.filter(
            branch_id=plan.branch_id,
            delivery_date=plan.delivery_date,
            known_at__lte=plan.as_of,
        )
        .order_by("kind", "event_key", "-known_at")
        .distinct("kind", "event_key")
    )
    return [
        {
            "kind": v.kind,
            "event_key": v.event_key,
            "known_at": v.known_at.astimezone(UTC).isoformat(),
            "details": v.details,
        }
        for v in versions
    ]


def _routes_on_delivery(plan: DailyPlan) -> list[DishRoute]:
    return list(
        DishRoute.objects.select_related("dish", "workshop")
        .filter(
            branch_id=plan.branch_id,
            dish__is_active=True,
            workshop__is_active=True,
            effective_from__lte=plan.delivery_date,
        )
        .filter(Q(effective_to__isnull=True) | Q(effective_to__gte=plan.delivery_date))
        .order_by("dish__sku_code")
    )


def _workshop_arrivals(plan: DailyPlan) -> dict[str, str]:
    headers = (
        DeliveryRouting.objects.filter(
            branch_id=plan.branch.code, delivery_date=plan.delivery_date
        )
        .values_list("workshop_headers", flat=True)
        .first()
    )
    if not isinstance(headers, dict):
        return {}
    result = {}
    for code, header in headers.items():
        try:
            result[code] = _hhmm(time.fromisoformat(header["delivery_time"]))
        except (KeyError, TypeError, ValueError):
            continue
    return result


def _calculate(
    plan: DailyPlan,
    *,
    external_forecast: ExternalForecast | None = None,
    forecast_issue: str | None = None,
) -> tuple[dict[str, Any], Request]:
    profile = BranchOrderProfile.objects.filter(branch_id=plan.branch_id).first()
    if profile is None:
        raise CalculationUnavailable("missing_order_profile")
    assignments = _routes_on_delivery(plan)
    if not assignments:
        raise CalculationUnavailable("empty_assortment")

    workshops = {route.dish.sku_code: route.workshop.code for route in assignments}
    arrivals = _workshop_arrivals(plan)
    opens_at, closes_at, expiries, intervals = _trading_intervals(
        profile, list(workshops), arrivals
    )
    bundle = build_demand_scenarios(
        plan.branch,
        as_of=plan.as_of,
        dishes=[route.dish for route in assignments],
        workshop_by_sku=workshops,
        interval_starts=intervals,
        closes_at=closes_at,
    )
    if (bundle.order_date, bundle.delivery_date) != (
        plan.order_date,
        plan.delivery_date,
    ):
        raise CalculationUnavailable("plan_calendar_changed")
    if not bundle.source_dates:
        raise CalculationUnavailable("missing_sales_history")

    unknown = set(bundle.unknown_risk_skus)
    dishes: list[Dish] = [
        {
            "sku": route.dish.sku_code,
            "workshop": route.workshop.code,
            "price_kopecks": route.dish.price_kopecks,
            "cost_kopecks": route.dish.cost_kopecks,
            "popular": route.dish.popular,
            "discountable": route.dish.discountable,
            "markdown_discount_bps": route.dish.markdown_discount_bps,
            "availability_known": route.dish.sku_code not in unknown,
            "expires_at": expiries[route.dish.sku_code],
            **(
                {"available_from": arrivals[route.workshop.code]}
                if route.workshop.code in arrivals
                else {}
            ),
        }
        for route in assignments
    ]
    warnings = list(bundle.warnings)
    if forecast_issue is not None:
        warnings.append(forecast_issue)
    if external_forecast is not None:
        warnings.extend(external_forecast.warnings)
    forecast_source_meta: dict[str, Any] = {
        "mode": "ml" if external_forecast is not None else "history",
        "forecast_version": (
            external_forecast.forecast_version if external_forecast else None
        ),
        "data_version": external_forecast.data_version if external_forecast else None,
        "source_by_sku": {
            route.dish.sku_code: (
                "ml"
                if (
                    external_forecast is not None
                    and route.dish.sku_code in external_forecast.expected_demand_by_sku
                )
                else "history"
            )
            for route in assignments
        },
        "expected_demand_by_sku": (
            dict(external_forecast.expected_demand_by_sku)
            if external_forecast is not None
            else {}
        ),
    }

    metadata = {
        "as_of": plan.as_of.astimezone(UTC).isoformat(),
        "strategy": {
            "version": STRATEGY_VERSION,
            "balance_percentile": BALANCE_PERCENTILE,
            "reserve_percentile": RESERVE_PERCENTILE,
        },
        "evaluation_rules_version": RULES_VERSION,
        "events": _known_events(plan),
        "catalog": {
            "dishes": [
                {
                    "sku": route.dish.sku_code,
                    "name": route.dish.name,
                    "category": route.dish.subcat,
                    "workshop_id": route.workshop.code,
                    "popular": route.dish.popular,
                    "cost_is_estimated": route.dish.cost_is_estimated,
                }
                for route in assignments
            ],
            "workshops": {
                route.workshop.code: route.workshop.name for route in assignments
            },
        },
        "sources": {
            "dates_by_sku": {
                sku: [value.isoformat() for value in dates]
                for sku, dates in bundle.source_dates_by_sku.items()
            },
            "routes_by_sku": {
                route.dish.sku_code: {
                    "workshop": route.workshop.code,
                    "warehouse_1c": route.warehouse_1c,
                    "onec_nomenclature_code": route.onec_nomenclature_code,
                    "effective_from": route.effective_from.isoformat(),
                    "effective_to": (
                        route.effective_to.isoformat() if route.effective_to else None
                    ),
                    "cost_is_estimated": route.dish.cost_is_estimated,
                }
                for route in assignments
            },
            "forecast": forecast_source_meta,
            "warnings": warnings,
        },
    }
    request: Request = {
        "branch_id": plan.branch.code,
        "delivery_date": plan.delivery_date.isoformat(),
        "timezone": plan.branch.timezone,
        "data_version": "",
        "opens_at": opens_at,
        "closes_at": closes_at,
        "markdown_at": MARKDOWN_AT,
        "interval_starts": intervals,
        "dishes": dishes,
        "scenarios": bundle.scenarios,
        "options": generate_options(dishes, bundle.scenarios, intervals),
    }
    fingerprint = json.dumps(
        {"request": request, **metadata},
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    request["data_version"] = hashlib.sha256(fingerprint.encode()).hexdigest()
    return {**metadata, "request": request}, request


@transaction.atomic
def ensure_plan_calculation(
    plan: DailyPlan,
    *,
    external_forecast: ExternalForecast | None = None,
    forecast_issue: str | None = None,
) -> PlanCalculation:
    """Reuse the frozen result under the same plan lock used by competing workers."""
    locked = (
        DailyPlan.objects.select_related("branch")
        .select_for_update(of=("self",))
        .get(pk=plan.pk)
    )
    existing = PlanCalculation.objects.filter(plan=locked).first()
    if existing is not None:
        return existing
    if locked.status != DailyPlan.Status.DRAFT:
        raise CalculationUnavailable("plan_confirmed")

    inputs, request = _calculate(
        locked,
        external_forecast=external_forecast,
        forecast_issue=forecast_issue,
    )
    return PlanCalculation.objects.create(
        plan=locked, inputs=inputs, evaluation=evaluate_orders(request)
    )


def prepare_daily_calculations(
    *, as_of: datetime | None = None, branch_code: str | None = None
) -> list[DailyCalculationResult]:
    """Fill the existing daily plans. A missing input only affects that branch."""
    results = []
    for plan_result in prepare_daily_plans(as_of=as_of, branch_code=branch_code):
        plan = plan_result.plan
        external_forecast = None
        forecast_issue = None
        if not PlanCalculation.objects.filter(plan=plan).exists():
            routes = _routes_on_delivery(plan)
            if routes:
                # Network call stays outside the DB transaction lock.
                dish_routes = {r.dish.sku_code: r.workshop.code for r in routes}
                external_forecast, forecast_issue = fetch_branch_forecast(
                    branch_id=plan.branch.code,
                    delivery_date=plan.delivery_date,
                    known_skus=dish_routes.keys(),
                    dish_routes=dish_routes,
                )
        try:
            calculation = ensure_plan_calculation(
                plan,
                external_forecast=external_forecast,
                forecast_issue=forecast_issue,
            )
        except CalculationUnavailable as exc:
            results.append(DailyCalculationResult(plan_result, None, str(exc)))
        else:
            results.append(DailyCalculationResult(plan_result, calculation))
    return results
