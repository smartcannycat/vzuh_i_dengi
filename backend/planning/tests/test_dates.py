"""Unit tests for local timezone T+1 date resolution edge cases."""

from __future__ import annotations

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfoNotFoundError

from django.test import SimpleTestCase

from backend.planning.services import resolve_order_and_delivery_dates


class ResolveOrderAndDeliveryDatesTests(SimpleTestCase):
    def test_month_boundary_jan_31_gives_feb_1(self) -> None:
        # 2026-01-31 12:00 Vladivostok (Saturday) -> delivery Sunday 2026-02-01
        as_of = datetime(2026, 1, 31, 2, 0, tzinfo=UTC)
        self.assertEqual(
            resolve_order_and_delivery_dates(as_of, "Asia/Vladivostok"),
            (date(2026, 1, 31), date(2026, 2, 1)),
        )

    def test_leap_year_and_non_leap_year_february_boundaries(self) -> None:
        # 2024 is a leap year: Feb 28 -> Feb 29, Feb 29 -> Mar 1
        self.assertEqual(
            resolve_order_and_delivery_dates(
                datetime(2024, 2, 28, 2, 0, tzinfo=UTC), "Asia/Vladivostok"
            ),
            (date(2024, 2, 28), date(2024, 2, 29)),
        )
        self.assertEqual(
            resolve_order_and_delivery_dates(
                datetime(2024, 2, 29, 2, 0, tzinfo=UTC), "Asia/Vladivostok"
            ),
            (date(2024, 2, 29), date(2024, 3, 1)),
        )
        # 2026 is not a leap year: Feb 28 -> Mar 1
        self.assertEqual(
            resolve_order_and_delivery_dates(
                datetime(2026, 2, 28, 2, 0, tzinfo=UTC), "Asia/Vladivostok"
            ),
            (date(2026, 2, 28), date(2026, 3, 1)),
        )

    def test_local_midnight_boundary_in_vladivostok(self) -> None:
        before_midnight_utc = datetime(2026, 1, 31, 13, 59, 59, tzinfo=UTC)
        at_midnight_utc = datetime(2026, 1, 31, 14, 0, 0, tzinfo=UTC)

        self.assertEqual(
            resolve_order_and_delivery_dates(before_midnight_utc, "Asia/Vladivostok"),
            (date(2026, 1, 31), date(2026, 2, 1)),
        )
        self.assertEqual(
            resolve_order_and_delivery_dates(at_midnight_utc, "Asia/Vladivostok"),
            (date(2026, 2, 1), date(2026, 2, 2)),
        )

    def test_dst_transitions_preserve_calendar_t_plus_one(self) -> None:
        # Europe/Berlin springs forward on 2026-03-29 and falls back on 2026-10-25
        spring_forward_utc = datetime(2026, 3, 29, 1, 30, tzinfo=UTC)
        fall_back_utc = datetime(2026, 10, 25, 1, 30, tzinfo=UTC)

        self.assertEqual(
            resolve_order_and_delivery_dates(spring_forward_utc, "Europe/Berlin"),
            (date(2026, 3, 29), date(2026, 3, 30)),
        )
        self.assertEqual(
            resolve_order_and_delivery_dates(fall_back_utc, "Europe/Berlin"),
            (date(2026, 10, 25), date(2026, 10, 26)),
        )

    def test_weekend_and_year_boundaries(self) -> None:
        sunday_vl = datetime(2026, 2, 1, 0, 30, tzinfo=UTC)
        self.assertEqual(
            resolve_order_and_delivery_dates(sunday_vl, "Asia/Vladivostok"),
            (date(2026, 2, 1), date(2026, 2, 2)),
        )
        new_years_eve_vl = datetime(2026, 12, 31, 5, 0, tzinfo=UTC)
        self.assertEqual(
            resolve_order_and_delivery_dates(new_years_eve_vl, "Asia/Vladivostok"),
            (date(2026, 12, 31), date(2027, 1, 1)),
        )

    def test_naive_datetime_and_unknown_timezone_are_rejected(self) -> None:
        with self.assertRaises(ValueError):
            resolve_order_and_delivery_dates(
                datetime(2026, 1, 31, 10, 0), "Asia/Vladivostok"
            )
        with self.assertRaises(ZoneInfoNotFoundError):
            resolve_order_and_delivery_dates(
                datetime(2026, 1, 31, 10, 0, tzinfo=UTC), "Mars/Olympus"
            )
