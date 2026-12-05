"""Translate dated catalog assignments into the transfer document contract."""

from collections.abc import Collection
from datetime import time

from django.db.models import Q

from backend.catalog.models import DishRoute
from backend.planning.models import DailyPlan
from backend.service.submissions import InvalidSelection
from backend.storage.models import DeliveryRouting
from backend.transfers import CatalogRoute, TransferHeader


def selected_catalog_routes(
    plan: DailyPlan, routing: DeliveryRouting, selected: Collection[str]
) -> dict[str, CatalogRoute]:
    """Resolve and lock the current assignments for the selected items."""
    assignments = (
        DishRoute.objects.select_related("dish", "workshop")
        .filter(
            branch_id=plan.branch_id,
            dish__sku_code__in=selected,
            dish__is_active=True,
            workshop__is_active=True,
            effective_from__lte=plan.delivery_date,
        )
        .filter(Q(effective_to__isnull=True) | Q(effective_to__gte=plan.delivery_date))
        .select_for_update(of=("self",))
        .order_by("dish__sku_code")
    )
    routes = {}
    for assignment in assignments:
        sku = assignment.dish.sku_code
        if sku in routes:
            raise InvalidSelection("ambiguous_route", sku)
        workshop = assignment.workshop
        settings = (
            routing.workshop_headers.get(workshop.code)
            if isinstance(routing.workshop_headers, dict)
            else None
        )
        try:
            header = TransferHeader(
                organization_ref=settings["organization_ref"],
                sender_warehouse_ref=assignment.warehouse_1c,
                recipient_warehouse_ref=settings["recipient_warehouse_ref"],
                menu_ref=workshop.menu_type_1c,
                purpose_ref=settings["purpose_ref"],
                delivery_time=time.fromisoformat(settings["delivery_time"]),
            )
            unit = settings["unit_ref"]
        except (KeyError, TypeError, ValueError) as exc:
            raise InvalidSelection("incomplete_route", sku) from exc
        routes[sku] = CatalogRoute(
            routing.branch_id,
            plan.delivery_date,
            sku,
            workshop.code,
            header,
            assignment.onec_nomenclature_code,
            unit,
            str(assignment.pk),
        )
    return routes
