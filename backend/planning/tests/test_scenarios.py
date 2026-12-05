"""PostgreSQL tests for 20-scenario demand builder, uncensoring, and leakage safety."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase

from backend.catalog.models import Branch, Dish
from backend.orders import evaluate_orders
from backend.planning.models import DailySalesFact
from backend.planning.scenarios import (
    DEFAULT_INTERVAL_STARTS,
    allocate_integer_demand,
    build_demand_scenarios,
    daytime_interval_weights,
    reconstruct_day_intervals,
)


class IntradayDisaggregationTests(SimpleTestCase):
    def test_allocate_integer_demand_preserves_exact_sum(self) -> None:
        for profile in ("breakfast", "factory", "togo"):
            weights = daytime_interval_weights(profile, DEFAULT_INTERVAL_STARTS)
            self.assertAlmostEqual(sum(weights), 1.0, places=9)
            for total in (0, 1, 2, 7, 13, 99):
                allocated = allocate_integer_demand(total, weights)
                self.assertEqual(sum(allocated), total)
                self.assertTrue(all(v >= 0 for v in allocated))

    def test_normal_day_preserves_daytime_and_markdown_sums_separately(self) -> None:
        series, gap = reconstruct_day_intervals(
            sale_date=date(2026, 11, 10),
            sku_code="SKU_001",
            qty_full_price=11,
            qty_markdown=3,
            is_stockout=False,
            unavailable_from_hour=None,
            profile_name="togo",
            interval_starts=DEFAULT_INTERVAL_STARTS,
        )
        self.assertIsNone(gap)
        self.assertEqual(len(series), 12)
        self.assertEqual(sum(series[:11]), 11)
        self.assertEqual(series[11], 3)

    def test_evening_demand_is_weighted_by_interval_duration(self) -> None:
        series, _ = reconstruct_day_intervals(
            sale_date=date(2026, 11, 10),
            sku_code="SKU_001",
            qty_full_price=7,
            qty_markdown=10,
            is_stockout=False,
            unavailable_from_hour=None,
            profile_name="togo",
            interval_starts=(*DEFAULT_INTERVAL_STARTS, "21:15", "22:00"),
            closes_at="22:15",
        )
        self.assertEqual(sum(series[:11]), 7)
        self.assertEqual(series[11:], [2, 6, 2])

    def test_stockout_marks_unavailable_intervals_and_uncensors_demand(self) -> None:
        series, gap = reconstruct_day_intervals(
            sale_date=date(2026, 11, 10),
            sku_code="SKU_001",
            qty_full_price=6,
            qty_markdown=0,
            is_stockout=True,
            unavailable_from_hour=Decimal("15.00"),
            profile_name="togo",
            interval_starts=DEFAULT_INTERVAL_STARTS,
        )
        self.assertIsNotNone(gap)
        assert gap is not None
        self.assertEqual(
            gap.unavailable_intervals,
            ("15:00", "16:00", "17:00", "18:00", "19:00", "20:00"),
        )
        # Observed hours [10:00..14:00] sum exactly to observed 6 units.
        self.assertEqual(sum(series[:5]), 6)
        # Unavailable hours [15:00..20:00] are uncensored (> 0), not zeroed out.
        self.assertGreater(sum(series[5:11]), 0)
        self.assertEqual(sum(series[5:11]), gap.estimated_unobserved_units)

    def test_stockout_at_2030_and_1000_preserve_gap_and_observed_sales(self) -> None:
        # Stockout at 20:30 must still record 20:00 slot as partially unavailable.
        series_late, gap_late = reconstruct_day_intervals(
            sale_date=date(2026, 11, 10),
            sku_code="SKU_001",
            qty_full_price=10,
            qty_markdown=0,
            is_stockout=True,
            unavailable_from_hour=Decimal("20.50"),
            profile_name="togo",
            interval_starts=DEFAULT_INTERVAL_STARTS,
        )
        self.assertIsNotNone(gap_late)
        assert gap_late is not None
        self.assertEqual(gap_late.unavailable_intervals, ("20:00",))
        self.assertEqual(
            sum(series_late[:11]), 10 + gap_late.estimated_unobserved_units
        )

        # Stockout at opening (10:00) must add unobserved units, never overwrite slot 0.
        series_open, gap_open = reconstruct_day_intervals(
            sale_date=date(2026, 11, 10),
            sku_code="SKU_001",
            qty_full_price=2,
            qty_markdown=0,
            is_stockout=True,
            unavailable_from_hour=Decimal("10.00"),
            profile_name="togo",
            interval_starts=DEFAULT_INTERVAL_STARTS,
        )
        self.assertIsNotNone(gap_open)
        assert gap_open is not None
        self.assertEqual(sum(series_open[:11]), 2 + gap_open.estimated_unobserved_units)
        self.assertGreaterEqual(series_open[0], 2)


class ScenarioBuilderIntegrationTests(TestCase):
    def setUp(self) -> None:
        self.branch = Branch.objects.create(
            code="tukhachevskogo-31",
            name="Тухачевского, 31",
            timezone="Asia/Vladivostok",
        )
        self.tz = ZoneInfo(self.branch.timezone)
        self.roll = Dish.objects.create(
            sku_code="SKU_010",
            name="Филадельфия Классик",
            subcat="Роллы",
            price_kopecks=66840,
            cost_kopecks=15676,
            markdown_discount_bps=5000,
            popular=True,
        )
        self.breakfast = Dish.objects.create(
            sku_code="SKU_004",
            name="Блины с ветчиной и сыром",
            subcat="Завтраки",
            price_kopecks=25638,
            cost_kopecks=8235,
            markdown_discount_bps=5000,
            popular=False,
        )
        self.workshop_map = {
            self.roll.sku_code: "TO_GO",
            self.breakfast.sku_code: "FACTORY",
        }

    def _add_fact(
        self,
        dish: Dish,
        sale_date: date,
        *,
        qty_full: int = 8,
        qty_promo: int = 0,
        qty_md: int = 1,
        promo_type: str = "none",
        is_stockout: bool = False,
        unavailable_from: Decimal | None = None,
        is_store_closed: bool = False,
        availability_known: bool = True,
        closed_at: datetime | None = None,
    ) -> DailySalesFact:
        default_closed = datetime.combine(
            sale_date, time(23, 0), tzinfo=self.tz
        ).astimezone(UTC)
        return DailySalesFact.objects.create(
            branch=self.branch,
            dish=dish,
            sale_date=sale_date,
            closed_at=closed_at or default_closed,
            is_store_closed=is_store_closed,
            qty_received=qty_full + qty_promo + qty_md,
            qty_full_price=qty_full,
            qty_promo=qty_promo,
            qty_markdown=qty_md,
            promo_type=promo_type,
            is_stockout=is_stockout,
            unavailable_from_hour=unavailable_from,
            availability_known=availability_known,
        )

    def _seed_25_closed_days(self, end_date: date) -> None:
        for offset in range(25):
            day = end_date - timedelta(days=offset)
            self._add_fact(self.roll, day, qty_full=8 + (offset % 3), qty_md=1)
            self._add_fact(self.breakfast, day, qty_full=4 + (offset % 2), qty_md=1)

    def test_future_day_and_late_closed_facts_do_not_change_scenarios_or_rec(
        self,
    ) -> None:
        # Order date = 2026-12-05 (Saturday) -> delivery = 2026-12-06 (Sunday)
        as_of = datetime(2026, 12, 5, 9, 0, tzinfo=self.tz).astimezone(UTC)
        self._seed_25_closed_days(date(2026, 12, 4))

        before = build_demand_scenarios(
            self.branch,
            as_of=as_of,
            dishes=[self.roll, self.breakfast],
            workshop_by_sku=self.workshop_map,
        )
        self.assertEqual(len(before.scenarios), 20)
        self.assertTrue(all(d < date(2026, 12, 5) for d in before.source_dates))

        # Inject extreme future-day facts AND a past day that closed AFTER as_of.
        self._add_fact(self.roll, date(2026, 12, 5), qty_full=500, qty_md=50)
        self._add_fact(self.roll, date(2026, 12, 6), qty_full=999, qty_md=99)
        self._add_fact(
            self.roll,
            date(2026, 11, 1),
            qty_full=777,
            closed_at=as_of + timedelta(minutes=1),
        )

        after = build_demand_scenarios(
            self.branch,
            as_of=as_of,
            dishes=[self.roll, self.breakfast],
            workshop_by_sku=self.workshop_map,
        )

        self.assertEqual(before.source_dates, after.source_dates)
        self.assertEqual(before.scenarios, after.scenarios)

        def _eval(bundle) -> dict:
            return evaluate_orders(
                {
                    "branch_id": self.branch.code,
                    "delivery_date": bundle.delivery_date.isoformat(),
                    "timezone": self.branch.timezone,
                    "data_version": "test-v1",
                    "opens_at": "10:00",
                    "markdown_at": "21:00",
                    "closes_at": "22:00",
                    "interval_starts": bundle.interval_starts,
                    "dishes": [
                        {
                            "sku": d.sku_code,
                            "workshop": self.workshop_map[d.sku_code],
                            "price_kopecks": d.price_kopecks,
                            "cost_kopecks": d.cost_kopecks,
                            "popular": d.popular,
                            "discountable": d.discountable,
                            "markdown_discount_bps": d.markdown_discount_bps,
                            "expires_at": "22:00",
                        }
                        for d in (self.roll, self.breakfast)
                    ],
                    "options": [
                        {
                            "id": oid,
                            "quantities": {
                                self.roll.sku_code: rq,
                                self.breakfast.sku_code: 5,
                            },
                        }
                        for oid, rq in (("lean", 8), ("balance", 10), ("stock", 12))
                    ],
                    "scenarios": bundle.scenarios,
                }
            )

        self.assertEqual(_eval(before), _eval(after))

    def test_excludes_promo_and_closed_store_days_and_prioritizes_day_type(
        self,
    ) -> None:
        as_of = datetime(2026, 12, 5, 9, 0, tzinfo=self.tz).astimezone(UTC)
        self._seed_25_closed_days(date(2026, 12, 4))

        # Mark one recent day as promo and another as store_closed.
        promo_day = date(2026, 12, 4)
        closed_day = date(2026, 12, 3)
        DailySalesFact.objects.filter(sale_date=promo_day).update(
            qty_promo=20, promo_type="price_cut_sku"
        )
        DailySalesFact.objects.filter(sale_date=closed_day).update(is_store_closed=True)

        bundle = build_demand_scenarios(
            self.branch,
            as_of=as_of,
            dishes=[self.roll, self.breakfast],
            workshop_by_sku=self.workshop_map,
        )
        self.assertNotIn(promo_day, bundle.source_dates)
        self.assertNotIn(closed_day, bundle.source_dates)
        # Delivery is Sunday (weekend): all available closed weekend days are included.
        weekend_count = sum(1 for d in bundle.source_dates if d.weekday() >= 5)
        self.assertGreaterEqual(weekend_count, 6)

    def test_new_popular_dish_without_history_yields_unknown_risk_in_orders(
        self,
    ) -> None:
        as_of = datetime(2026, 12, 5, 9, 0, tzinfo=self.tz).astimezone(UTC)
        self._seed_25_closed_days(date(2026, 12, 4))

        new_hit = Dish.objects.create(
            sku_code="SKU_078",
            name="Новый хит-ролл",
            subcat="Роллы",
            price_kopecks=50000,
            cost_kopecks=15000,
            markdown_discount_bps=5000,
            popular=True,
        )
        workshops = {**self.workshop_map, new_hit.sku_code: "TO_GO"}
        bundle = build_demand_scenarios(
            self.branch,
            as_of=as_of,
            dishes=[self.roll, new_hit],
            workshop_by_sku=workshops,
        )
        self.assertEqual(bundle.unknown_risk_skus, [new_hit.sku_code])

        evaluation = evaluate_orders(
            {
                "branch_id": self.branch.code,
                "delivery_date": bundle.delivery_date.isoformat(),
                "timezone": self.branch.timezone,
                "data_version": "test-v1",
                "opens_at": "10:00",
                "markdown_at": "21:00",
                "closes_at": "22:00",
                "interval_starts": bundle.interval_starts,
                "dishes": [
                    {
                        "sku": d.sku_code,
                        "workshop": workshops[d.sku_code],
                        "price_kopecks": d.price_kopecks,
                        "cost_kopecks": d.cost_kopecks,
                        "popular": d.popular,
                        "discountable": d.discountable,
                        "availability_known": d.sku_code
                        not in bundle.unknown_risk_skus,
                        "expires_at": "22:00",
                    }
                    for d in (self.roll, new_hit)
                ],
                "options": [
                    {
                        "id": oid,
                        "quantities": {
                            self.roll.sku_code: 12,
                            new_hit.sku_code: q,
                        },
                    }
                    for oid, q in (("lean", 2), ("balance", 4), ("stock", 6))
                ],
                "scenarios": bundle.scenarios,
            }
        )
        self.assertIsNone(evaluation["recommended_id"])
        self.assertEqual(evaluation["reason_code"], "unknown_popular_risk")
        self.assertIn(
            f"unknown_availability:{new_hit.sku_code}", evaluation["warnings"]
        )
        self.assertIsNone(
            evaluation["options"]["balance"]["dishes"][new_hit.sku_code][
                "shortage_rate"
            ]
        )

    def test_daily_sales_fact_database_constraints(self) -> None:
        self._add_fact(self.roll, date(2026, 12, 1))
        with self.assertRaises(IntegrityError), transaction.atomic():
            self._add_fact(self.roll, date(2026, 12, 1))
        with self.assertRaises(IntegrityError), transaction.atomic():
            self._add_fact(
                self.roll,
                date(2026, 12, 2),
                is_stockout=True,
                unavailable_from=Decimal("25.00"),
            )

    def test_novelty_with_partial_history_is_not_zero_padded_and_marked_unknown(
        self,
    ) -> None:
        as_of = datetime(2026, 12, 5, 9, 0, tzinfo=self.tz).astimezone(UTC)
        self._seed_25_closed_days(date(2026, 12, 4))

        novelty = Dish.objects.create(
            sku_code="SKU_079",
            name="Новинка 5 дней",
            subcat="Роллы",
            price_kopecks=45000,
            cost_kopecks=12000,
            markdown_discount_bps=5000,
            popular=True,
        )
        for offset in range(5):
            self._add_fact(
                novelty, date(2026, 12, 4) - timedelta(days=offset), qty_full=7
            )

        bundle = build_demand_scenarios(
            self.branch,
            as_of=as_of,
            dishes=[self.roll, novelty],
            workshop_by_sku={**self.workshop_map, novelty.sku_code: "TO_GO"},
        )
        self.assertIn(novelty.sku_code, bundle.unknown_risk_skus)
        # All 20 scenarios for novelty must keep 7 daytime units (no 0-padding).
        for scenario in bundle.scenarios:
            self.assertEqual(sum(scenario["demand"][novelty.sku_code][:11]), 7)

    def test_single_sku_long_promo_and_full_stockout_do_not_zero_out_scenarios(
        self,
    ) -> None:
        as_of = datetime(2026, 12, 5, 9, 0, tzinfo=self.tz).astimezone(UTC)
        # Seed 45 days: days 1..20 are promo for roll ONLY; days 21..45 are regular.
        for offset in range(45):
            day = date(2026, 12, 4) - timedelta(days=offset)
            self._add_fact(self.breakfast, day, qty_full=4, qty_md=1)
            if offset < 20:
                self._add_fact(
                    self.roll,
                    day,
                    qty_full=0,
                    qty_promo=25,
                    promo_type="price_cut_sku",
                )
            elif offset == 20:
                # Full stockout with zero receipt and no last_sale_hour -> excluded.
                self._add_fact(
                    self.roll,
                    day,
                    qty_full=0,
                    qty_md=0,
                    is_stockout=True,
                    unavailable_from=None,
                )
            else:
                self._add_fact(self.roll, day, qty_full=9, qty_md=1)

        # Older weekday outside the 20 selected dates must not poison unknown_risk_skus.
        self._add_fact(
            self.roll,
            date(2026, 8, 3),
            qty_full=9,
            availability_known=False,
        )

        bundle = build_demand_scenarios(
            self.branch,
            as_of=as_of,
            dishes=[self.roll, self.breakfast],
            workshop_by_sku=self.workshop_map,
        )
        self.assertNotIn(self.roll.sku_code, bundle.unknown_risk_skus)
        for scenario in bundle.scenarios:
            self.assertEqual(sum(scenario["demand"][self.roll.sku_code][:11]), 9)
