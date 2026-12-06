"""Idempotent historical trading and delivery seeding for isolated demo branches."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from backend.catalog.models import Branch, DishRoute
from backend.orders import Request, evaluate_orders
from backend.orders.models import MAX_SHORTAGES
from backend.planning.models import DailyPlan
from backend.reporting.imports import (
    AvailabilityFeed,
    ClosingEvidence,
    Delivery,
    FactBatch,
    Feed,
    Feeds,
    Movement,
    Sale,
    TradingDay,
    Unavailability,
    Writeoff,
    import_facts,
)
from backend.service.catalog_routing import selected_catalog_routes
from backend.service.drafts import popular_risks
from backend.service.screen_snapshot import screen_snapshot
from backend.service.submissions import prepare_submissions
from backend.storage.models import (
    DeliveryRouting,
    DraftCalculation,
    ForecastPublication,
    MovementClose,
    Order,
    ReconciliationDay,
    TransferJob,
)
from backend.storage.snapshots import route_snapshot
from backend.transfers import PlanRef

if TYPE_CHECKING:
    from collections.abc import Callable

    from django.contrib.auth.base_user import AbstractBaseUser

MAX_HISTORY_DAYS = 60


@dataclass(frozen=True)
class _DishSaleOutcome:
    regular_qty: int
    promo_qty: int
    markdown_qty: int
    surplus_qty: int
    damage_qty: int
    staff_qty: int
    stockout_hour: int | None


def _require_demo_branch(branch: Branch) -> None:
    if branch.code != "demo" and not branch.code.startswith("demo-"):
        raise ValueError("Demo analytics history may only be seeded on demo branches.")


def _manager_edits(
    base_quantities: dict[str, int], skus: list[str], day_index: int
) -> dict[str, int]:
    """Adjust a deterministic subset of SKUs so recommendation diffs are populated."""
    edited = dict(base_quantities)
    count = len(skus)
    for offset in range(6):
        sku = skus[(day_index * 5 + offset * 11) % count]
        delta = 1 if offset % 2 == 0 else -1
        edited[sku] = max(1, edited[sku] + delta)
    return edited


def _simulate_day_outcome(
    *,
    received_qty: int,
    day_index: int,
    sku_index: int,
    is_popular: bool,
    discountable: bool,
    weekday: int,
) -> _DishSaleOutcome:
    """Split received portions cleanly across sale types, write-offs, and stockouts."""
    if received_qty <= 0:
        return _DishSaleOutcome(0, 0, 0, 0, 0, 0, None)

    seed = day_index * 31 + sku_index * 17 + weekday * 7
    busy_day = weekday in (4, 5)
    surplus_qty = 0
    if received_qty >= 4 and (seed % (7 if busy_day else 5) == 0):
        surplus_qty = 1
    elif received_qty >= 7 and seed % 13 == 0:
        surplus_qty = 2

    damage_qty = 1 if received_qty >= 5 and seed % 29 == 0 and surplus_qty == 0 else 0
    staff_qty = (
        1
        if received_qty >= 4 and seed % 37 == 0 and surplus_qty == 0 and damage_qty == 0
        else 0
    )

    sold_total = max(0, received_qty - surplus_qty - damage_qty - staff_qty)
    promo_qty = 1 if sold_total >= 3 and (sku_index + day_index) % 9 == 0 else 0
    markdown_qty = (
        1
        if discountable and surplus_qty == 0 and sold_total >= 4 and seed % 4 == 0
        else 0
    )
    regular_qty = max(0, sold_total - promo_qty - markdown_qty)

    stockout_hour = None
    if is_popular and sold_total == received_qty and (day_index + sku_index) % 6 == 0:
        stockout_hour = 20 if (seed % 2 == 0) else 21
    return _DishSaleOutcome(
        regular_qty=regular_qty,
        promo_qty=promo_qty,
        markdown_qty=markdown_qty,
        surplus_qty=surplus_qty,
        damage_qty=damage_qty,
        staff_qty=staff_qty,
        stockout_hour=stockout_hour,
    )


def _ensure_historical_order(
    *,
    branch: Branch,
    actor: AbstractBaseUser,
    delivery_day: date,
    day_index: int,
    build_input: Callable[[DailyPlan, bool], tuple[Request, dict]],
    build_routing: Callable[[DailyPlan, dict[str, str]], None],
) -> tuple[Order, list[TransferJob]]:
    existing = Order.objects.filter(
        branch_id=branch.code, delivery_date=delivery_day
    ).first()
    if existing is not None:
        jobs = list(
            TransferJob.objects.filter(
                order=existing, version=existing.version
            ).order_by("workshop_id")
        )
        return existing, jobs

    tz = ZoneInfo(branch.timezone)
    order_day = delivery_day - timedelta(days=1)
    as_of = datetime.combine(order_day, time(10, 0), tz)
    issued_at = datetime.combine(order_day, time(10, 15), tz)
    confirmed_at = datetime.combine(order_day, time(18, 30), tz)

    plan, created = DailyPlan.objects.get_or_create(
        branch=branch,
        delivery_date=delivery_day,
        defaults={
            "order_date": order_day,
            "as_of": as_of,
            "status": DailyPlan.Status.CONFIRMED,
        },
    )
    if not created and plan.status != DailyPlan.Status.CONFIRMED:
        plan.status = DailyPlan.Status.CONFIRMED
        plan.save(update_fields=["status", "updated_at"])

    request, catalog = build_input(plan, False)
    if not DeliveryRouting.objects.filter(
        branch_id=branch.code, delivery_date=delivery_day
    ).exists():
        build_routing(plan, catalog["workshops"])
    routing = DeliveryRouting.objects.get(
        branch_id=branch.code, delivery_date=delivery_day
    )

    original = evaluate_orders(request)
    selected_id = original["recommended_id"] or "balance"
    recommended_quantities = next(
        o["quantities"] for o in request["options"] if o["id"] == selected_id
    )
    skus = sorted(recommended_quantities)
    edited_quantities = _manager_edits(recommended_quantities, skus, day_index)
    edited_options = [
        {
            "id": opt["id"],
            "quantities": edited_quantities
            if opt["id"] == selected_id
            else opt["quantities"],
        }
        for opt in request["options"]
    ]
    edited_eval = evaluate_orders({**request, "options": edited_options})
    current = edited_eval["options"][selected_id]
    risk_cases = popular_risks(current)
    elevated = any(
        count is not None and count > MAX_SHORTAGES for count in risk_cases.values()
    )

    selected_skus = [sku for sku, qty in edited_quantities.items() if qty > 0]
    routes = selected_catalog_routes(plan, routing, selected_skus)
    ref = PlanRef(
        str(plan.pk),
        plan.version,
        branch.code,
        order_day,
        delivery_day,
        branch.timezone,
    )
    submissions = prepare_submissions(
        ref, edited_quantities, reviewed=routes, current=routes.values()
    )

    calc_id = str(uuid4())
    order = Order.objects.create(
        id=ref.order_id,
        daily_plan=plan,
        branch_id=branch.code,
        order_date=order_day,
        delivery_date=delivery_day,
        timezone=branch.timezone,
        version=plan.version,
        calculation_id=calc_id,
        assessment_version=plan.version,
        quantities=edited_quantities,
        popular_risk_cases=risk_cases,
        reviewed_routes={sku: route_snapshot(r) for sku, r in routes.items()},
        confirmed_at=confirmed_at,
        confirmed_by=actor,
        reason="Корректировка по локальному спросу" if elevated else "",
    )
    DraftCalculation.objects.create(
        id=calc_id,
        order=order,
        version=order.version,
        option_id=selected_id,
        inputs=request,
        catalog=catalog,
        original=original,
        current=current,
        screen_context=screen_snapshot(plan, order, request),
    )

    rec_totals = original["options"][selected_id]["total"]
    rec_sold = sum(
        Decimal(rec_totals[key])
        for key in ("mean_full_price_sales", "mean_discount_sales")
    )
    ForecastPublication.objects.get_or_create(
        order=order,
        defaults={
            "calculation_id": calc_id,
            "issued_at": issued_at,
            "as_of": as_of,
            "sold_units": rec_sold,
        },
    )

    jobs = [
        TransferJob(
            id=UUID(sub.submission_id),
            order=order,
            version=order.version,
            workshop_id=sub.workshop_id,
            payload=sub.payload(),
            status=TransferJob.Status.REGISTERED,
            next_attempt_at=confirmed_at,
            document_ref=f"DEMO-1C-{delivery_day.isoformat()}-{sub.workshop_id}",
            document_number=f"ВЖ-{delivery_day.strftime('%m%d')}-{idx + 1}",
        )
        for idx, sub in enumerate(submissions)
    ]
    TransferJob.objects.bulk_create(jobs)
    return order, jobs


def _build_deliveries_for_day(
    *,
    jobs: list[TransferJob],
    delivery_day: date,
    day_index: int,
    tz: ZoneInfo,
) -> tuple[list[Delivery], dict[str, int]]:
    ship_at = datetime.combine(delivery_day, time(7, 30), tz)
    recv_at = datetime.combine(delivery_day, time(9, 15), tz)
    close_at = datetime.combine(delivery_day, time(9, 30), tz)

    deliveries: list[Delivery] = []
    received_by_sku: dict[str, int] = {}
    for job in jobs:
        payload = job.payload
        movements: list[Movement] = []
        for idx, line in enumerate(payload["lines"]):
            sku = line["sku"]
            qty = int(line["quantity"])
            shortfall = 1 if qty >= 4 and (day_index + idx) % 19 == 0 else 0
            received = max(0, qty - shortfall)
            received_by_sku[sku] = received_by_sku.get(sku, 0) + received
            if not MovementClose.objects.filter(submission=job).exists():
                movements.append(
                    Movement(
                        source="demo-1c",
                        external_id=f"demo-ship-{delivery_day.isoformat()}-{sku}",
                        occurred_at=ship_at,
                        item_ref=line["item_ref"],
                        unit_ref=line["unit_ref"],
                        kind="shipment",
                        quantity=qty,
                    )
                )
                movements.append(
                    Movement(
                        source="demo-1c",
                        external_id=f"demo-recv-{delivery_day.isoformat()}-{sku}",
                        occurred_at=recv_at,
                        item_ref=line["item_ref"],
                        unit_ref=line["unit_ref"],
                        kind="receipt",
                        quantity=received,
                    )
                )
        if not MovementClose.objects.filter(submission=job).exists():
            deliveries.append(
                Delivery(
                    submission_id=job.pk,
                    base_document_ref=job.document_ref or "",
                    organization_ref=payload["organization_ref"],
                    sender_warehouse_ref=payload["sender_warehouse_ref"],
                    recipient_warehouse_ref=payload["recipient_warehouse_ref"],
                    close=ClosingEvidence(
                        recorded_at=close_at,
                        shipment_closed_at=ship_at,
                        receipt_closed_at=recv_at,
                    ),
                    movements=movements,
                )
            )
    return deliveries, received_by_sku


def seed_demo_analytics(
    branch: Branch,
    actor: AbstractBaseUser,
    *,
    end_date: date,
    days: int = 30,
    build_input: Callable[[DailyPlan, bool], tuple[Request, dict]],
    build_routing: Callable[[DailyPlan, dict[str, str]], None],
) -> int:
    """Populate trailing demo trading facts, deliveries, and confirmed history.

    Uses the standard ``import_facts`` pipeline so overview, product history,
    recommendations, and daily reconciliation work without special-case mocks.
    Returns the number of newly seeded trading days.
    """
    _require_demo_branch(branch)
    if not 1 <= days <= MAX_HISTORY_DAYS:
        raise ValueError(f"days must be between 1 and {MAX_HISTORY_DAYS}.")

    route_rows = list(
        DishRoute.objects.filter(
            branch=branch,
            effective_from__lte=end_date,
            dish__is_active=True,
            workshop__is_active=True,
        )
        .select_related("dish")
        .order_by("dish__sku_code")
    )
    if not route_rows:
        raise ValueError("Cannot seed analytics without active catalog routes.")

    dishes = {row.dish.sku_code: row.dish for row in route_rows}
    ordered_skus = sorted(dishes)
    popular_skus = {sku for sku, dish in dishes.items() if dish.popular}
    tz = ZoneInfo(branch.timezone)

    days_to_import: list[TradingDay] = []
    deliveries_to_import: list[Delivery] = []

    for day_index in range(days):
        delivery_day = end_date - timedelta(days=days - 1 - day_index)
        order, jobs = _ensure_historical_order(
            branch=branch,
            actor=actor,
            delivery_day=delivery_day,
            day_index=day_index,
            build_input=build_input,
            build_routing=build_routing,
        )
        deliveries, received_by_sku = _build_deliveries_for_day(
            jobs=jobs,
            delivery_day=delivery_day,
            day_index=day_index,
            tz=tz,
        )
        deliveries_to_import.extend(deliveries)

        if ReconciliationDay.objects.filter(branch=branch, date=delivery_day).exists():
            continue

        facts: list[Sale | Writeoff | Unavailability] = []
        weekday = delivery_day.weekday()
        day_end = datetime.combine(delivery_day, time(22, 0), tz)
        regular_at = datetime.combine(delivery_day, time(16, 0), tz)
        promo_at = datetime.combine(delivery_day, time(18, 0), tz)
        markdown_at = datetime.combine(delivery_day, time(21, 15), tz)
        writeoff_at = datetime.combine(delivery_day, time(22, 5), tz)

        for sku_index, sku in enumerate(ordered_skus):
            dish = dishes[sku]
            received = received_by_sku.get(sku, order.quantities.get(sku, 0))
            outcome = _simulate_day_outcome(
                received_qty=received,
                day_index=day_index,
                sku_index=sku_index,
                is_popular=dish.popular,
                discountable=bool(dish.markdown_discount_bps),
                weekday=weekday,
            )
            prefix = f"demo-{delivery_day.isoformat()}-{sku}"
            if outcome.regular_qty > 0:
                facts.append(
                    Sale(
                        source="demo-pos",
                        external_id=f"{prefix}-reg",
                        occurred_at=regular_at,
                        stream="sales",
                        category="regular",
                        sku=sku,
                        quantity=outcome.regular_qty,
                        amount_kopecks=outcome.regular_qty * dish.price_kopecks,
                    )
                )
            if outcome.promo_qty > 0:
                promo_price = (dish.price_kopecks * 4) // 5
                facts.append(
                    Sale(
                        source="demo-pos",
                        external_id=f"{prefix}-promo",
                        occurred_at=promo_at,
                        stream="sales",
                        category="promo",
                        sku=sku,
                        quantity=outcome.promo_qty,
                        amount_kopecks=outcome.promo_qty * promo_price,
                    )
                )
            if outcome.markdown_qty > 0:
                markdown_price = (dish.price_kopecks + 1) // 2
                facts.append(
                    Sale(
                        source="demo-pos",
                        external_id=f"{prefix}-md",
                        occurred_at=markdown_at,
                        stream="sales",
                        category="markdown",
                        sku=sku,
                        quantity=outcome.markdown_qty,
                        amount_kopecks=outcome.markdown_qty * markdown_price,
                    )
                )
            for kind, qty in (
                ("surplus", outcome.surplus_qty),
                ("damage", outcome.damage_qty),
                ("staff", outcome.staff_qty),
            ):
                if qty > 0:
                    facts.append(
                        Writeoff(
                            source="demo-1c",
                            external_id=f"{prefix}-wo-{kind}",
                            occurred_at=writeoff_at,
                            stream="writeoffs",
                            category=kind,
                            sku=sku,
                            quantity=qty,
                            amount_kopecks=qty * dish.cost_kopecks,
                        )
                    )
            if outcome.stockout_hour is not None:
                facts.append(
                    Unavailability(
                        source="demo-shelf",
                        external_id=f"{prefix}-oos",
                        occurred_at=datetime.combine(
                            delivery_day, time(outcome.stockout_hour, 15), tz
                        ),
                        ended_at=day_end,
                        stream="availability",
                        sku=sku,
                    )
                )

        days_to_import.append(
            TradingDay(
                date=delivery_day,
                recorded_at=datetime.combine(delivery_day, time(23, 15), tz),
                is_open=True,
                is_final=True,
                feeds=Feeds(
                    sales=Feed(source="demo-pos", basis="detail", complete=True),
                    writeoffs=Feed(source="demo-1c", basis="detail", complete=True),
                    availability=AvailabilityFeed(
                        source="demo-shelf", complete=True, tracked_skus=popular_skus
                    ),
                ),
                facts=facts,
            )
        )

    if days_to_import or deliveries_to_import:
        import_facts(
            FactBatch(
                branch_id=branch.code,
                days=days_to_import,
                deliveries=deliveries_to_import,
            )
        )
    return len(days_to_import)
