"""Route resolution services for a branch and delivery date."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from django.db.models import Q

from backend.planning.models import Branch

from .models import Dish, DishRoute


class CatalogRoutingError(ValueError):
    """Raised when a dish does not have exactly one route on a delivery date."""


class MissingDishRouteError(CatalogRoutingError):
    """Raised when no active route exists for a dish on a delivery date."""


class AmbiguousDishRouteError(CatalogRoutingError):
    """Raised when multiple overlapping routes match the same delivery date."""


@dataclass(frozen=True)
class ResolvedDishRoute:
    """Resolved workshop, 1C warehouse, and 1C nomenclature code for a dish."""

    sku_code: str
    workshop_code: str
    warehouse_1c: str
    onec_nomenclature_code: str
    effective_from: date
    effective_to: date | None


def resolve_dish_route(
    branch: Branch,
    dish: Dish,
    delivery_date: date,
) -> ResolvedDishRoute:
    """Resolve the unique workshop, warehouse, and 1C code for one dish on a date."""
    matches = list(
        DishRoute.objects.select_related("workshop")
        .filter(
            branch=branch,
            dish=dish,
            effective_from__lte=delivery_date,
        )
        .filter(Q(effective_to__isnull=True) | Q(effective_to__gte=delivery_date))
        .order_by("effective_from")
    )
    if not matches:
        raise MissingDishRouteError(
            f"No active route for branch={branch.code}, "
            f"sku={dish.sku_code} on {delivery_date.isoformat()}"
        )
    if len(matches) > 1:
        raise AmbiguousDishRouteError(
            f"Multiple active routes ({len(matches)}) for branch={branch.code}, "
            f"sku={dish.sku_code} on {delivery_date.isoformat()}"
        )
    route = matches[0]
    return ResolvedDishRoute(
        sku_code=dish.sku_code,
        workshop_code=route.workshop.code,
        warehouse_1c=route.warehouse_1c,
        onec_nomenclature_code=route.onec_nomenclature_code,
        effective_from=route.effective_from,
        effective_to=route.effective_to,
    )


def resolve_branch_routes(
    branch: Branch,
    delivery_date: date,
    dishes: Sequence[Dish] | None = None,
) -> dict[str, ResolvedDishRoute]:
    """Resolve unique routes for all requested (or active) dishes on delivery_date."""
    target_dishes = (
        list(dishes)
        if dishes is not None
        else list(Dish.objects.filter(is_active=True).order_by("sku_code"))
    )
    if not target_dishes:
        return {}

    dish_ids = [dish.pk for dish in target_dishes]
    active_routes = (
        DishRoute.objects.select_related("dish", "workshop")
        .filter(
            branch=branch,
            dish_id__in=dish_ids,
            effective_from__lte=delivery_date,
        )
        .filter(Q(effective_to__isnull=True) | Q(effective_to__gte=delivery_date))
        .order_by("dish__sku_code", "effective_from")
    )

    by_sku: dict[str, list[DishRoute]] = defaultdict(list)
    for route in active_routes:
        by_sku[route.dish.sku_code].append(route)

    missing_skus: list[str] = []
    ambiguous_skus: list[str] = []
    resolved: dict[str, ResolvedDishRoute] = {}
    for dish in target_dishes:
        matches = by_sku.get(dish.sku_code, [])
        if not matches:
            missing_skus.append(dish.sku_code)
        elif len(matches) > 1:
            ambiguous_skus.append(dish.sku_code)
        else:
            route = matches[0]
            resolved[dish.sku_code] = ResolvedDishRoute(
                sku_code=dish.sku_code,
                workshop_code=route.workshop.code,
                warehouse_1c=route.warehouse_1c,
                onec_nomenclature_code=route.onec_nomenclature_code,
                effective_from=route.effective_from,
                effective_to=route.effective_to,
            )

    if ambiguous_skus:
        raise AmbiguousDishRouteError(
            f"Ambiguous routes for branch={branch.code} "
            f"on {delivery_date.isoformat()}: "
            f"{', '.join(sorted(ambiguous_skus))}"
        )
    if missing_skus:
        raise MissingDishRouteError(
            f"Missing routes for branch={branch.code} on {delivery_date.isoformat()}: "
            f"{', '.join(sorted(missing_skus))}"
        )
    return resolved
