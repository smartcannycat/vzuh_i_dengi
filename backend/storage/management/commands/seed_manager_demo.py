"""Prepare an isolated, reproducible manager order, never on a GET request."""

import os
from datetime import datetime, time
from uuid import uuid4
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q

from backend.access import MANAGER, grant_role
from backend.catalog.importer import import_pilot_catalog
from backend.catalog.models import Branch, Dish, DishRoute, Workshop
from backend.orders import Request, evaluate_orders
from backend.planning.models import DailyPlan
from backend.planning.publications import record_forecast_publication
from backend.planning.services import ensure_daily_plan
from backend.service.confirmation import create_plan_draft
from backend.service.drafts import popular_risks
from backend.service.screen_snapshot import screen_snapshot
from backend.storage.demo_analytics import MAX_HISTORY_DAYS, seed_demo_analytics
from backend.storage.models import (
    BranchManager,
    DeliveryRouting,
    DraftCalculation,
    Order,
)


def demo_input(plan: DailyPlan, unknown: bool) -> tuple[Request, dict]:
    rows = list(
        DishRoute.objects.filter(
            branch=plan.branch,
            effective_from__lte=plan.delivery_date,
            dish__is_active=True,
            workshop__is_active=True,
        )
        .filter(Q(effective_to__isnull=True) | Q(effective_to__gte=plan.delivery_date))
        .select_related("dish", "workshop")
        .order_by("dish__sku_code")
    )
    if len(rows) != 77:
        raise CommandError("Expected 77 active pilot routes.")
    catalog = {"dishes": [], "workshops": {}}
    dishes = []
    base = {}
    for i, row in enumerate(rows):
        dish, workshop = row.dish, row.workshop
        sku = dish.sku_code
        catalog["workshops"][workshop.code] = workshop.name
        catalog["dishes"].append(
            {
                "sku": sku,
                "name": dish.name,
                "category": dish.subcat,
                "workshop_id": workshop.code,
                "popular": dish.popular,
                "cost_is_estimated": dish.cost_is_estimated,
            }
        )
        dishes.append(
            {
                "sku": sku,
                "workshop": workshop.code,
                "price_kopecks": dish.price_kopecks,
                "cost_kopecks": dish.cost_kopecks,
                "popular": dish.popular,
                "discountable": bool(dish.markdown_discount_bps),
                "markdown_discount_bps": dish.markdown_discount_bps,
                "expires_at": "22:00",
            }
        )
        base[sku] = 9 if dish.popular else 3 + i % 3
    if unknown:
        next(d for d in dishes if d["popular"])["availability_known"] = False
    # With 9 portions a hit falls short twice, with 8 it falls short three times.
    offsets = [-2] * 4 + [-1] * 13 + [0, 1, 1]
    request: Request = {
        "branch_id": plan.branch.code,
        "delivery_date": plan.delivery_date.isoformat(),
        "timezone": plan.branch.timezone,
        "data_version": "manager-demo-v1",
        "opens_at": "10:00",
        "markdown_at": "21:00",
        "closes_at": "22:00",
        "interval_starts": [f"{h}:00" for h in range(10, 22)],
        "dishes": dishes,
        "options": [
            {"id": "lean", "quantities": {sku: q - 1 for sku, q in base.items()}},
            {"id": "balance", "quantities": base},
            {
                "id": "stock",
                "quantities": {
                    d["sku"]: base[d["sku"]] + int(d["popular"]) for d in dishes
                },
            },
        ],
        "scenarios": [
            {
                "id": f"s{i:02d}",
                "demand": {sku: [0] * 10 + [q + offset, 1] for sku, q in base.items()},
            }
            for i, offset in enumerate(offsets)
        ],
    }
    return request, catalog


def demo_routing(plan: DailyPlan, workshops: dict[str, str]) -> None:
    tz = ZoneInfo(plan.branch.timezone)
    window = {
        "opens_at": datetime.combine(plan.order_date, time.min, tz).isoformat(),
        "closes_at": datetime.combine(plan.delivery_date, time.min, tz).isoformat(),
    }
    header = {
        "organization_ref": "DEMO-ORG",
        "recipient_warehouse_ref": "DEMO-BRANCH",
        "purpose_ref": "DEMO-SALES",
        "unit_ref": "DEMO-PORTION",
        "delivery_time": "10:00",
    }
    DeliveryRouting.objects.create(
        branch_id=plan.branch.code,
        delivery_date=plan.delivery_date,
        routes=[],
        workshop_headers=dict.fromkeys(workshops, header),
        submission_windows=dict.fromkeys(workshops, window),
    )


class Command(BaseCommand):
    help = (
        "Seed synthetic T+1 orders for frontend development. Use an isolated demo DB."
    )

    def add_arguments(self, parser):
        parser.add_argument("--branch", default="demo")
        parser.add_argument("--unknown-risk", action="store_true")
        parser.add_argument(
            "--with-analytics",
            action="store_true",
            help="Seed trailing demo history, deliveries, and reconciliation facts.",
        )
        parser.add_argument("--history-days", type=int, default=30)

    @transaction.atomic
    def handle(self, *args, **options):
        password = os.getenv("DEMO_PASSWORD")
        if not password:
            raise CommandError("Set DEMO_PASSWORD for the local manager account.")
        code = options["branch"]
        if code != "demo" and not code.startswith("demo-"):
            raise CommandError("Use demo or a demo-* branch.")
        users = get_user_model().objects
        actor = users.filter(username="demo-manager").first()
        if actor is None:
            if any(model.objects.exists() for model in (Branch, Dish, Workshop, Order)):
                raise CommandError("Use an empty isolated demo database.")
            actor = users.create_user(username="demo-manager", password=password)
            grant_role(actor, MANAGER)
        elif not actor.check_password(password):
            raise CommandError("The existing demo password does not match.")
        if Branch.objects.exclude(
            Q(code="demo") | Q(code__startswith="demo-")
        ).exists():
            raise CommandError("Use an isolated database with demo branches only.")
        branch, created = Branch.objects.get_or_create(
            code=code, defaults={"name": f"Тухачевского, 31 ({code})"}
        )
        if created:
            branch.full_clean()
            BranchManager.objects.create(branch_id=code, user=actor)
            import_pilot_catalog(branch)
        elif not BranchManager.objects.filter(branch_id=code, user=actor).exists():
            raise CommandError("Branch is not assigned to the demo manager.")
        history_days = options["history_days"]
        if options["with_analytics"] and not 1 <= history_days <= MAX_HISTORY_DAYS:
            raise CommandError(
                f"--history-days must be between 1 and {MAX_HISTORY_DAYS}."
            )
        plan = ensure_daily_plan(branch).plan
        if Order.objects.filter(daily_plan=plan).exists():
            self.stdout.write(f"{code}: existing order {plan.pk} unchanged")
        else:
            request, catalog = demo_input(plan, options["unknown_risk"])
            demo_routing(plan, catalog["workshops"])
            original = evaluate_orders(request)
            selected = original["recommended_id"] or "balance"
            current = original["options"][selected]
            quantities = next(
                o["quantities"] for o in request["options"] if o["id"] == selected
            )
            order = create_plan_draft(
                plan.pk,
                actor,
                version=plan.version,
                calculation_id=str(uuid4()),
                quantities=quantities,
                popular_risk_cases=popular_risks(current),
            )
            DraftCalculation.objects.create(
                id=order.calculation_id,
                order=order,
                version=order.version,
                option_id=selected,
                inputs=request,
                catalog=catalog,
                original=original,
                current=current,
                screen_context=screen_snapshot(plan, order, request),
            )
            record_forecast_publication(order, plan.as_of, original)
            self.stdout.write(
                f"{code}: {plan.delivery_date}, "
                f"{len(quantities)} SKUs, order {order.pk}"
            )
        if options["with_analytics"]:
            seeded_days = seed_demo_analytics(
                branch,
                actor,
                end_date=plan.order_date,
                days=history_days,
                build_input=demo_input,
                build_routing=demo_routing,
            )
            self.stdout.write(f"{code}: seeded {seeded_days} analytics days")
