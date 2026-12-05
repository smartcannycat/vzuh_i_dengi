"""Repeatable importer for the 77-SKU pilot catalog and default 1C routes."""

from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from statistics import median

from django.db import transaction
from django.db.models import Q

from .models import Branch, Dish, DishRoute, Workshop

DEFAULT_PILOT_CATALOG_PATH = (
    Path(__file__).resolve().parents[2] / "data" / "sku_catalog_v1.csv"
)
DEFAULT_EFFECTIVE_FROM = date(2024, 1, 1)

PILOT_WORKSHOPS: dict[str, dict[str, str]] = {
    "TO_GO": {
        "name": "Доставка-роллы (TO GO)",
        "default_warehouse_1c": "100 лет Вл-ку пр-кт, 129а (рс)",
        "menu_type_1c": "МАРКЕТЫ",
    },
    "FACTORY": {
        "name": "Центральный (Фабрика)",
        "default_warehouse_1c": "Часовитина, 10в (фабрика)",
        "menu_type_1c": "Маркет заказ на ФАБРИКУ (Часовитина 10в)",
    },
}

MIN_TRUSTED_MARGIN_PCT = Decimal("45.0")
CLAMPED_FLOOR_MARGIN_PCT = Decimal("55.0")
CLAMPED_MARGIN_OFFSET = Decimal("10.0")
PILOT_EVENING_MARKDOWN_BPS = 5000
PILOT_POPULAR_MIN_SALES_QTY = 150


@dataclass(frozen=True)
class ParsedCatalogDish:
    """Normalized row parsed from sku_catalog_v1.csv."""

    sku_code: str
    dept: str
    subcat: str
    name: str
    price_kopecks: int
    cost_kopecks: int
    cost_is_estimated: bool
    markdown_discount_bps: int
    popular: bool


@dataclass(frozen=True)
class CatalogImportResult:
    """Summary of an idempotent pilot catalog import."""

    total_dishes: int
    created_dishes: int
    updated_dishes: int
    estimated_cost_count: int
    non_discountable_count: int
    popular_count: int
    routes_created: int
    routes_updated: int


def _rub_to_kopecks(raw: Decimal) -> int:
    return int((raw * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _estimate_cost_kopecks(price_rub: Decimal, margin_pct: Decimal) -> int:
    cost_rub = price_rub * (Decimal("1") - margin_pct / Decimal("100"))
    return _rub_to_kopecks(cost_rub)


def parse_pilot_catalog_csv(
    csv_path: Path,
    *,
    popular_min_sales_qty: int = PILOT_POPULAR_MIN_SALES_QTY,
) -> list[ParsedCatalogDish]:
    """Parse pilot CSV with deterministic SKU codes, cost flags, and popular hits."""
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        raw_rows = list(csv.DictReader(handle))

    if not raw_rows:
        raise ValueError(f"Catalog CSV is empty: {csv_path}")

    sorted_rows = sorted(
        raw_rows,
        key=lambda row: (
            row["dept"].strip(),
            row["subcat"].strip(),
            row["name"].strip(),
        ),
    )

    subcat_margins: dict[str, list[Decimal]] = defaultdict(list)
    dept_margins: dict[str, list[Decimal]] = defaultdict(list)
    for row in sorted_rows:
        margin_raw = row["margin_pct"].strip()
        if not margin_raw:
            continue
        margin_val = Decimal(margin_raw)
        if margin_val >= MIN_TRUSTED_MARGIN_PCT:
            subcat_margins[row["subcat"].strip()].append(margin_val)
            dept_margins[row["dept"].strip()].append(margin_val)

    subcat_median = {
        key: Decimal(str(median(vals))) for key, vals in subcat_margins.items()
    }
    dept_median = {
        key: Decimal(str(median(vals))) for key, vals in dept_margins.items()
    }

    parsed: list[ParsedCatalogDish] = []
    for index, row in enumerate(sorted_rows, start=1):
        dept = row["dept"].strip()
        subcat = row["subcat"].strip()
        name = row["name"].strip()
        price_rub = Decimal(row["unit_price_rub"].strip())
        cost_raw = row["unit_cost_rub"].strip()
        margin_raw = row["margin_pct"].strip()
        sales_qty = int(row.get("sales_qty", "0").strip() or "0")
        discount_flag = row["evening_discount_50"].strip()
        if discount_flag not in {"Да", "Нет"}:
            raise ValueError(
                f"Unexpected evening_discount_50 value '{discount_flag}' for '{name}'"
            )

        med_margin = subcat_median.get(subcat) or dept_median.get(dept)
        if med_margin is None:
            raise ValueError(f"Cannot compute fallback margin for '{name}'")

        if not cost_raw:
            cost_kopecks = _estimate_cost_kopecks(price_rub, med_margin)
            cost_is_estimated = True
        elif margin_raw and Decimal(margin_raw) < MIN_TRUSTED_MARGIN_PCT:
            clamped_margin = max(
                CLAMPED_FLOOR_MARGIN_PCT, med_margin - CLAMPED_MARGIN_OFFSET
            )
            cost_kopecks = _estimate_cost_kopecks(price_rub, clamped_margin)
            cost_is_estimated = True
        else:
            cost_kopecks = _rub_to_kopecks(Decimal(cost_raw))
            cost_is_estimated = False

        parsed.append(
            ParsedCatalogDish(
                sku_code=row.get("sku_code", "").strip() or f"SKU_{index:03d}",
                dept=dept,
                subcat=subcat,
                name=name,
                price_kopecks=_rub_to_kopecks(price_rub),
                cost_kopecks=cost_kopecks,
                cost_is_estimated=cost_is_estimated,
                markdown_discount_bps=(
                    PILOT_EVENING_MARKDOWN_BPS if discount_flag == "Да" else 0
                ),
                popular=sales_qty >= popular_min_sales_qty,
            )
        )
    return parsed


def import_pilot_catalog(
    branch: Branch,
    *,
    csv_path: Path = DEFAULT_PILOT_CATALOG_PATH,
    effective_from: date = DEFAULT_EFFECTIVE_FROM,
    popular_min_sales_qty: int = PILOT_POPULAR_MIN_SALES_QTY,
) -> CatalogImportResult:
    """Idempotently import workshops, 77 dishes, and non-overlapping 1C routes."""
    parsed_dishes = parse_pilot_catalog_csv(
        csv_path, popular_min_sales_qty=popular_min_sales_qty
    )

    created_dishes = 0
    updated_dishes = 0
    routes_created = 0
    routes_updated = 0

    with transaction.atomic():
        workshops: dict[str, Workshop] = {}
        for dept_code in sorted({item.dept for item in parsed_dishes}):
            meta = PILOT_WORKSHOPS.get(
                dept_code,
                {
                    "name": dept_code,
                    "default_warehouse_1c": f"Склад {dept_code} (тест 1С)",
                    "menu_type_1c": "",
                },
            )
            workshop, _ = Workshop.objects.update_or_create(
                code=dept_code,
                defaults={
                    "name": meta["name"],
                    "default_warehouse_1c": meta["default_warehouse_1c"],
                    "menu_type_1c": meta["menu_type_1c"],
                    "is_active": True,
                },
            )
            workshops[dept_code] = workshop

        existing_by_name = {dish.name: dish for dish in Dish.objects.all()}
        for item in parsed_dishes:
            existing_dish = existing_by_name.get(item.name)
            if existing_dish is not None:
                # Preserve stable sku_code if dish already exists by name.
                existing_dish.subcat = item.subcat
                existing_dish.price_kopecks = item.price_kopecks
                existing_dish.cost_kopecks = item.cost_kopecks
                existing_dish.cost_is_estimated = item.cost_is_estimated
                existing_dish.markdown_discount_bps = item.markdown_discount_bps
                existing_dish.popular = item.popular
                existing_dish.is_active = True
                existing_dish.save(
                    update_fields=[
                        "subcat",
                        "price_kopecks",
                        "cost_kopecks",
                        "cost_is_estimated",
                        "markdown_discount_bps",
                        "popular",
                        "is_active",
                        "updated_at",
                    ]
                )
                dish = existing_dish
                updated_dishes += 1
            else:
                dish = Dish.objects.create(
                    sku_code=item.sku_code,
                    name=item.name,
                    subcat=item.subcat,
                    price_kopecks=item.price_kopecks,
                    cost_kopecks=item.cost_kopecks,
                    cost_is_estimated=item.cost_is_estimated,
                    markdown_discount_bps=item.markdown_discount_bps,
                    popular=item.popular,
                    is_active=True,
                )
                existing_by_name[dish.name] = dish
                created_dishes += 1

            workshop = workshops[item.dept]
            # Close prior open/overlapping routes ending on or after effective_from
            # so PostgreSQL ExclusionConstraint never sees overlapping ranges.
            DishRoute.objects.filter(
                branch=branch,
                dish=dish,
                effective_from__lt=effective_from,
            ).filter(
                Q(effective_to__isnull=True) | Q(effective_to__gte=effective_from)
            ).update(effective_to=effective_from - timedelta(days=1))

            _, route_created = DishRoute.objects.update_or_create(
                branch=branch,
                dish=dish,
                effective_from=effective_from,
                defaults={
                    "workshop": workshop,
                    "warehouse_1c": workshop.default_warehouse_1c,
                    "onec_nomenclature_code": f"1C-TEST-{dish.sku_code}",
                    "effective_to": None,
                },
            )
            if route_created:
                routes_created += 1
            else:
                routes_updated += 1

    return CatalogImportResult(
        total_dishes=len(parsed_dishes),
        created_dishes=created_dishes,
        updated_dishes=updated_dishes,
        estimated_cost_count=sum(1 for d in parsed_dishes if d.cost_is_estimated),
        non_discountable_count=sum(
            1 for d in parsed_dishes if d.markdown_discount_bps == 0
        ),
        popular_count=sum(1 for d in parsed_dishes if d.popular),
        routes_created=routes_created,
        routes_updated=routes_updated,
    )
