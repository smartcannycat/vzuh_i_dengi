"""Streaming idempotent importer for closed-day sales CSV (fact_daily_1c format)."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from django.db import transaction
from django.utils import timezone as django_timezone

from backend.catalog.models import Branch, Dish
from backend.planning.models import DailySalesFact

UPDATE_FIELDS = [
    "closed_at",
    "is_store_closed",
    "qty_received",
    "qty_full_price",
    "qty_promo",
    "qty_markdown",
    "qty_writeoff",
    "promo_type",
    "is_stockout",
    "unavailable_from_hour",
    "availability_known",
    "updated_at",
]


@dataclass(frozen=True)
class HistoryImportResult:
    """Summary of an idempotent daily sales history import."""

    rows_processed: int
    skipped_unknown_skus: int


def _parse_bool(raw: str) -> bool:
    normalized = raw.strip().lower()
    if normalized in {"true", "1", "yes"}:
        return True
    if normalized in {"false", "0", "no", ""}:
        return False
    raise ValueError(f"Invalid boolean value: {raw!r}")


def _flush_batch(batch_by_key: dict[tuple[date, str], DailySalesFact]) -> int:
    if not batch_by_key:
        return 0
    rows = list(batch_by_key.values())
    DailySalesFact.objects.bulk_create(
        rows,
        update_conflicts=True,
        unique_fields=["branch", "dish", "sale_date"],
        update_fields=UPDATE_FIELDS,
    )
    batch_by_key.clear()
    return len(rows)


def import_daily_sales_csv(
    branch: Branch,
    csv_path: Path,
    *,
    close_hour_local: int = 23,
    batch_size: int = 2000,
) -> HistoryImportResult:
    """Idempotently stream and upsert daily sales facts from fact_daily_1c CSV."""
    branch_tz = ZoneInfo(branch.timezone)
    dishes_by_sku = {dish.sku_code: dish for dish in Dish.objects.all()}
    now_utc = django_timezone.now()

    rows_processed = 0
    skipped_unknown_skus = 0
    batch_by_key: dict[tuple[date, str], DailySalesFact] = {}

    with transaction.atomic(), csv_path.open("r", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            sku_code = row["sku_id"].strip()
            dish = dishes_by_sku.get(sku_code)
            if dish is None:
                skipped_unknown_skus += 1
                continue

            sale_date = date.fromisoformat(row["date"].strip())
            closed_at = datetime.combine(
                sale_date,
                time(hour=close_hour_local, minute=0),
                tzinfo=branch_tz,
            ).astimezone(UTC)

            qty_received = int(row["qty_received"])
            qty_full = int(row["qty_full_price"])
            qty_promo = int(row["qty_promo"])
            qty_markdown = int(row["qty_markdown_50"])
            qty_writeoff = int(row["qty_writeoff"])
            is_stockout = _parse_bool(row["is_stockout"])
            promo_type = row.get("promo_type", "none").strip() or "none"

            last_sale_raw = row.get("last_sale_hour", "").strip()
            parsed_hour = Decimal(last_sale_raw) if last_sale_raw else None
            unavailable_from = (
                parsed_hour
                if is_stockout and parsed_hour is not None and parsed_hour >= 0
                else None
            )

            op_override = row.get("op_override", "").strip()
            is_store_closed = op_override == "store_closed" or (
                sale_date.month == 1
                and sale_date.day == 1
                and qty_received == 0
                and qty_full == 0
                and qty_promo == 0
                and qty_markdown == 0
            )

            batch_by_key[(sale_date, sku_code)] = DailySalesFact(
                branch=branch,
                dish=dish,
                sale_date=sale_date,
                closed_at=closed_at,
                is_store_closed=is_store_closed,
                qty_received=qty_received,
                qty_full_price=qty_full,
                qty_promo=qty_promo,
                qty_markdown=qty_markdown,
                qty_writeoff=qty_writeoff,
                promo_type=promo_type,
                is_stockout=is_stockout,
                unavailable_from_hour=unavailable_from,
                availability_known=True,
                updated_at=now_utc,
            )
            if len(batch_by_key) >= batch_size:
                rows_processed += _flush_batch(batch_by_key)

        rows_processed += _flush_batch(batch_by_key)

    return HistoryImportResult(
        rows_processed=rows_processed,
        skipped_unknown_skus=skipped_unknown_skus,
    )
