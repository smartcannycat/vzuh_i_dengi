"""PostgreSQL integration tests for idempotent daily sales CSV import."""

from __future__ import annotations

import tempfile
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.test import TestCase

from backend.catalog.models import Branch, Dish
from backend.planning.history_importer import import_daily_sales_csv
from backend.planning.models import DailySalesFact

SAMPLE_HEADER = (
    "date,sku_id,promo_type,qty_received,qty_full_price,"
    "qty_promo,qty_markdown_50,qty_writeoff,is_stockout,last_sale_hour"
)
SAMPLE_CSV = "\n".join(
    [
        SAMPLE_HEADER,
        "2026-01-01,SKU_001,none,0,0,0,0,0,false,",
        "2026-01-02,SKU_001,none,10,8,0,1,1,false,19.45",
        "2026-01-03,SKU_001,none,6,6,0,0,0,true,15.50",
        "2026-01-04,SKU_001,price_cut_sku,12,0,11,1,0,false,20.10",
        "2026-01-04,SKU_001,price_cut_sku,12,0,12,0,0,false,-1.0",
        "2026-01-04,SKU_999,none,5,5,0,0,0,false,18.00",
    ]
)


class DailySalesHistoryImporterTests(TestCase):
    def setUp(self) -> None:
        self.branch = Branch.objects.create(
            code="tukhachevskogo-31",
            name="Тухачевского, 31",
            timezone="Asia/Vladivostok",
        )
        self.dish = Dish.objects.create(
            sku_code="SKU_001",
            name="Бенто Карри",
            subcat="Бенто",
            price_kopecks=52444,
            cost_kopecks=15567,
            markdown_discount_bps=5000,
        )

    def test_imports_and_updates_idempotently_with_channel_separation(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = Path(tmpdir) / "fact_daily_1c.csv"
            csv_path.write_text(SAMPLE_CSV, encoding="utf-8")

            first = import_daily_sales_csv(self.branch, csv_path)
            second = import_daily_sales_csv(self.branch, csv_path)

        self.assertEqual(first.rows_processed, 4)
        self.assertEqual(first.skipped_unknown_skus, 1)
        self.assertEqual(second.rows_processed, 4)
        self.assertEqual(DailySalesFact.objects.count(), 4)

        jan1 = DailySalesFact.objects.get(sale_date=date(2026, 1, 1))
        self.assertTrue(jan1.is_store_closed)
        self.assertIsNone(jan1.unavailable_from_hour)

        jan2 = DailySalesFact.objects.get(sale_date=date(2026, 1, 2))
        self.assertFalse(jan2.is_store_closed)
        self.assertEqual(jan2.qty_full_price, 8)
        self.assertEqual(jan2.qty_markdown, 1)
        self.assertIsNone(jan2.unavailable_from_hour)

        jan3 = DailySalesFact.objects.get(sale_date=date(2026, 1, 3))
        self.assertTrue(jan3.is_stockout)
        self.assertEqual(jan3.unavailable_from_hour, Decimal("15.50"))

        jan4 = DailySalesFact.objects.get(sale_date=date(2026, 1, 4))
        self.assertEqual(jan4.qty_full_price, 0)
        self.assertEqual(jan4.qty_promo, 12)
        self.assertEqual(jan4.promo_type, "price_cut_sku")
        self.assertIsNone(jan4.unavailable_from_hour)
