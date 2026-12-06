"""Branch product history and comparisons against confirmed order snapshots."""

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Q

from backend.catalog.models import Branch, Dish, DishRoute
from backend.reporting.facts import Measure, Trading, combine, delivery_lines, measured
from backend.reporting.overview import (
    day_coverage,
    default_period,
    fulfillment_summary,
    rubles,
    sales_series,
)
from backend.reporting.reconciliation import (
    confirmed_orders_with_movements,
    trading_days_with_facts,
)
from backend.service.confirmation import OrderRejection

ONE_DAY = timedelta(days=1)


class BranchAnalytics:
    @transaction.atomic
    def __init__(
        self, branch_id: str, bounds: tuple[date, date] | None, *, compare: bool = False
    ):
        branch = (
            Branch.objects.select_for_update(no_key=True).filter(code=branch_id).first()
        )
        if branch is None:
            raise OrderRejection("not_found", "branch_not_found")
        self.start, self.end = bounds or default_period(branch)
        length = self.end - self.start + ONE_DAY
        before = self.start - length if compare else self.start
        self.bounds = (self.start, self.end)
        self.context = {
            "branch_id": branch.code,
            "branch_name": branch.name,
            "timezone": branch.timezone,
            "data_mode": "demo"
            if branch.code == "demo" or branch.code.startswith("demo-")
            else "live",
            "period": {"from": self.start, "to": self.end},
        }
        records = list(
            trading_days_with_facts()
            .filter(branch=branch, date__range=(before, self.end))
            .order_by("date")
        )
        self.orders = list(
            confirmed_orders_with_movements()
            .filter(branch_id=branch_id, delivery_date__range=self.bounds)
            .select_related("calculation")
            .order_by("-delivery_date", "pk")
        )
        self.lines = {
            order.pk: {line.sku: line for line in delivery_lines(order)}
            for order in self.orders
        }
        self.deliveries = defaultdict(list)
        for order in self.orders:
            for sku, line in self.lines[order.pk].items():
                self.deliveries[sku].append((order, line))

        self.names = dict(Dish.objects.values_list("sku_code", "name"))
        self.routes = defaultdict(list)
        for sku, start, end in DishRoute.objects.filter(
            Q(effective_to__isnull=True) | Q(effective_to__gte=before),
            branch=branch,
            effective_from__lte=self.end,
        ).values_list("dish__sku_code", "effective_from", "effective_to"):
            self.routes[sku].append((start, end))
        self.current_known = (
            sum(record.date >= self.start for record in records) == length.days
        )
        self.previous_known = (
            sum(record.date < self.start for record in records) == length.days
        )
        self.current = {}
        self.previous = {}
        for record in records:
            if record.is_open:
                (self.current if record.date >= self.start else self.previous)[
                    record.date
                ] = Trading(record)

    def label(self, sku: str) -> dict:
        if sku not in self.names:
            raise OrderRejection("not_found", "sku_not_found")
        return {"sku": sku, "name": self.names[sku]}

    def periods_for_sku(self, sku: str, days: dict) -> dict:
        periods = self.routes[sku]
        return {
            day: trade
            for day, trade in days.items()
            if sku in trade.by_sku
            or sku in trade.tracked
            or any(start <= day <= (end or self.end) for start, end in periods)
        }

    def products(self) -> dict:
        seen = self.routes.keys() | self.deliveries.keys()
        for trade in self.current.values():
            seen.update(trade.by_sku.keys() | trade.tracked)
        items = []
        for sku in sorted(seen):
            product = self.product_facts(sku)
            row = product.summary()
            if (
                any(
                    row[key] is not None
                    for key in ("sold_units", "revenue_rub", "written_units")
                )
                or product.deliveries
                or row["availability"]["coverage"] != "none"
            ):
                items.append(row)
        mode = (
            "financial"
            if any(row["revenue_rub"] is not None for row in items)
            else "history"
        )
        if mode == "history":
            for row in items:
                row["change_percent"] = None
        return {**self.context, "mode": mode, "items": items}

    def product_facts(self, sku: str):
        return ProductFacts(self, self.label(sku))

    def delivery_history(self, sku: str) -> list:
        self.label(sku)
        return [delivery_row(order, line) for order, line in self.deliveries[sku]]

    def recommendations(self, scope: str) -> tuple[dict, list]:
        rows = []
        all_rows = 0
        both_known = {"manual": 0, "model": 0}
        changes = {"manual": 0, "model": 0}
        changed_orders = {"manual": set(), "model": set()}
        for order in self.orders:
            calculation = getattr(order, "calculation", None)
            inputs = {}
            names = {}
            selected = recommended = {}
            if (
                calculation
                and calculation.version == order.version
                and calculation.pk == order.calculation_id
            ):
                inputs = {
                    option["id"]: option["quantities"]
                    for option in calculation.inputs["options"]
                }
                selected = inputs.get(calculation.option_id, {})
                recommended = inputs.get(calculation.original["recommended_id"], {})
                names = {
                    dish["sku"]: dish["name"] for dish in calculation.catalog["dishes"]
                }
            for sku, quantity in sorted(order.quantities.items()):
                all_rows += 1
                differences = set()
                for kind, base in (
                    ("manual", selected.get(sku)),
                    ("model", recommended.get(sku)),
                ):
                    if base is not None:
                        both_known[kind] += 1
                        if base != quantity:
                            differences.add(kind)
                            changes[kind] += 1
                            changed_orders[kind].add(order.pk)
                if scope != "all" and scope not in differences:
                    continue
                line = self.lines[order.pk].get(sku)
                rows.append(
                    {
                        "sku": sku,
                        "name": names.get(sku, self.names.get(sku, sku)),
                        "order_id": order.pk,
                        "order_version": order.version,
                        "calculation_id": order.calculation_id if inputs else None,
                        "delivery_date": order.delivery_date,
                        "selected_option_units": selected.get(sku),
                        "model_recommended_units": recommended.get(sku),
                        "recommended_units": selected.get(sku),
                        "ordered_units": quantity,
                        "fulfillment": fulfillment_summary(
                            [line] if line else [], empty_known=True
                        ),
                        "delivery_result": None,
                        "result": None,
                    }
                )
        return {
            **self.context,
            "scope": scope,
            "confirmed_orders": len(self.orders),
            "confirmed_positions": all_rows,
            "manual_comparable_positions": both_known["manual"],
            "model_comparable_positions": both_known["model"],
            "changed_orders": len(changed_orders["manual"]),
            "model_changed_orders": len(changed_orders["model"]),
            "changed_positions": changes["manual"],
            "model_changed_positions": changes["model"],
        }, rows


def delivery_row(order, line) -> dict:
    job = line.submission
    facts = (
        [
            fact
            for fact in job.movement_facts.all()
            if fact.sku == line.sku and fact.kind == "receipt" and not fact.voided
        ]
        if job
        else []
    )
    close = getattr(getattr(job, "movement_close", None), "receipt_closed_at", None)
    return {
        "order_id": order.pk,
        "order_version": order.version,
        "delivery_date": order.delivery_date,
        "workshop_id": job.workshop_id if job else None,
        "fulfillment": fulfillment_summary([line], empty_known=False),
        "receipts": [
            {
                "receipt_id": f"{fact.source}:{fact.external_id}",
                "received_at": fact.occurred_at,
                "units": fact.quantity,
            }
            for fact in sorted(
                facts, key=lambda row: (row.occurred_at, row.source, row.external_id)
            )
        ]
        if facts or close
        else None,
        # Trading facts carry no batch or receipt reference.
        "delivery_result": None,
    }


def sales_quantities(trading: Trading, sku: str) -> dict:
    rows = trading.by_sku.get(sku, {}).get("sales", [])
    ready = trading.ready("sales")
    details = trading.feeds.get("sales", {}).get("basis") == "detail"
    if not details and rows:
        return {
            key: Measure()
            for key in ("sold", "regular", "promo", "markdown", "returns")
        }

    def gross(*, category=None, sign=1):
        return measured(
            (
                max(0, sign * row.quantity) if row.quantity is not None else None
                for row in rows
                if category is None or category == row.category
            ),
            ready=ready,
        )

    return {
        "sold": gross(),
        "regular": gross(category="regular"),
        "promo": gross(category="promo"),
        "markdown": gross(category="markdown"),
        "returns": gross(sign=-1),
    }


class ProductFacts:
    def __init__(self, dataset: BranchAnalytics, product: dict):
        self.dataset = dataset
        self.label = product
        self.sku = product["sku"]
        current = dataset.periods_for_sku(self.sku, dataset.current)
        self.days = {day: trade.commerce(self.sku) for day, trade in current.items()}
        self.sales = {
            day: sales_quantities(trade, self.sku) for day, trade in current.items()
        }
        self.gross = [row["sold"] for row in self.sales.values()]
        self.revenue = [row["revenue_kopecks"] for row in self.days.values()]
        self.waste = [row["writeoff_units"] for row in self.days.values()]
        self.waste_cost = [row["writeoff_cost_kopecks"] for row in self.days.values()]
        self.deliveries = dataset.deliveries[self.sku]
        self.fulfillment = fulfillment_summary(
            [line for _, line in self.deliveries], empty_known=dataset.current_known
        )
        gaps = [trade.availability(self.sku)[0] for trade in current.values()]
        known = combine(gaps)
        stockout_days = sum(gap.value is not None and gap.value > 0 for gap in gaps)
        minutes = (known.value + 30) // 60 if stockout_days else None
        self.availability = {
            "coverage": "none" if known.value is None else "partial",
            "stockout_days": stockout_days or None,
            "unavailable_minutes": minutes,
            "observed_minutes": minutes,
            "expected_minutes": None,
        }

    def _change_percent(self):
        ds = self.dataset
        if not (ds.previous_known and ds.current_known):
            return None
        current = combine(self.gross)
        previous = combine(
            sales_quantities(trade, self.sku)["sold"]
            for trade in ds.periods_for_sku(self.sku, ds.previous).values()
        )
        return (
            float(100 * Decimal(current.value - previous.value) / previous.value)
            if current.complete and previous.complete and previous.value > 0
            else None
        )

    def summary(self) -> dict:
        return {
            **self.label,
            "sold_units": combine(self.gross).value,
            "revenue_rub": rubles(combine(self.revenue).value),
            "change_percent": self._change_percent(),
            "profit_rub": None,
            "profit_estimated": False,
            "written_units": combine(self.waste).value,
            "spoiled_units": None,
            "coverage": {
                "sold_units": day_coverage(self.gross),
                "revenue_rub": day_coverage(self.revenue),
                "profit_rub": day_coverage(()),
                "written_units": day_coverage(self.waste),
                "spoiled_units": day_coverage(()),
            },
            "fulfillment": self.fulfillment,
            "availability": self.availability,
        }

    def detail(self) -> dict:
        sold = {
            day: row["sold"].value
            for day, row in self.sales.items()
            if row["sold"].value is not None
        }
        complete = {day for day in sold if self.sales[day]["sold"].complete}
        mix = {
            key: [row[kind] for row in self.sales.values()]
            for key, kind in (
                ("full_price_units", "regular"),
                ("promo_units", "promo"),
                ("markdown_units", "markdown"),
                ("returned_units", "returns"),
            )
        }
        mix["net_sold_units"] = [row["sold_units"] for row in self.days.values()]
        revenue = combine(self.revenue).value
        written = combine(self.waste).value
        latest = next(
            (
                {
                    "date": order.delivery_date,
                    "ordered_units": line.measures["ordered_units"].value,
                    "written_units": None,
                    "sold_out": None,
                }
                for order, line in self.deliveries
                if line.measures["shipped_units"].value is not None
                or line.measures["received_units"].value is not None
            ),
            None,
        )
        return {
            **self.dataset.context,
            **self.label,
            "financials": {
                "covered_days": day_coverage(self.revenue)["covered_days"],
                "coverage": {
                    "revenue_rub": day_coverage(self.revenue),
                    "discount_rub": day_coverage(()),
                    "profit_rub": day_coverage(()),
                },
                "revenue_rub": rubles(revenue),
                "discount_rub": None,
                "profit_rub": None,
                "profit_estimated": False,
                "written_units": written,
                "spoiled_units": None,
            }
            if revenue is not None
            else None,
            "history": sales_series(*self.dataset.bounds, sold, complete),
            "daily_sales": [
                {
                    "date": day,
                    "sold_units": units,
                    "coverage": "complete" if day in complete else "partial",
                }
                for day, units in sold.items()
            ],
            "sales_mix": {
                **{key: combine(values).value for key, values in mix.items()},
                "coverage": {key: day_coverage(values) for key, values in mix.items()},
            },
            "written_units": written,
            "spoiled_units": None,
            "writeoff_cost_rub": rubles(combine(self.waste_cost).value),
            "writeoff_coverage": {
                "written_units": day_coverage(self.waste),
                "spoiled_units": day_coverage(()),
                "writeoff_cost_rub": day_coverage(self.waste_cost),
            },
            "fulfillment": self.fulfillment,
            "availability": self.availability,
            "delivery": latest,
        }
