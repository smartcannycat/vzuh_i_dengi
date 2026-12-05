"""PostgreSQL integration tests for repeatable 77-SKU pilot catalog import."""

from __future__ import annotations

from datetime import date
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from backend.catalog.importer import import_pilot_catalog
from backend.catalog.models import Branch, Dish, DishRoute, Workshop
from backend.catalog.services import resolve_branch_routes
from backend.orders import evaluate_orders


class PilotCatalogImporterTests(TestCase):
    def setUp(self) -> None:
        self.branch = Branch.objects.create(
            code="tukhachevskogo-31",
            name="Тухачевского, 31",
            timezone="Asia/Vladivostok",
        )

    def test_imports_all_77_pilot_dishes_with_exact_flags_and_groups(self) -> None:
        result = import_pilot_catalog(self.branch)

        self.assertEqual(result.total_dishes, 77)
        self.assertEqual(result.created_dishes, 77)
        self.assertEqual(result.updated_dishes, 0)
        self.assertEqual(result.estimated_cost_count, 6)
        self.assertEqual(result.non_discountable_count, 8)
        self.assertGreater(result.popular_count, 0)
        self.assertEqual(
            Dish.objects.filter(popular=True).count(), result.popular_count
        )
        self.assertTrue(Dish.objects.get(name="Филадельфия Классик").popular)
        self.assertEqual(result.routes_created, 77)
        self.assertEqual(result.routes_updated, 0)

        self.assertEqual(Dish.objects.count(), 77)
        self.assertEqual(Workshop.objects.count(), 2)
        self.assertEqual(
            DishRoute.objects.filter(
                branch=self.branch, workshop__code="TO_GO"
            ).count(),
            31,
        )
        self.assertEqual(
            DishRoute.objects.filter(
                branch=self.branch, workshop__code="FACTORY"
            ).count(),
            46,
        )

        odd_discountable = Dish.objects.filter(markdown_discount_bps__gt=0).exclude(
            price_kopecks__isnull=True
        )
        odd_count = sum(1 for d in odd_discountable if d.price_kopecks % 2 == 1)
        self.assertEqual(odd_count, 25)
        self.assertEqual(Dish.objects.filter(markdown_discount_bps=5000).count(), 69)
        self.assertEqual(Dish.objects.filter(markdown_discount_bps=0).count(), 8)

        bento_fish = Dish.objects.get(name="Бенто Фиш")
        self.assertEqual(bento_fish.price_kopecks, 51429)
        self.assertEqual(bento_fish.cost_kopecks, 17570)
        self.assertFalse(bento_fish.cost_is_estimated)
        self.assertEqual(bento_fish.markdown_discount_bps, 5000)
        self.assertTrue(bento_fish.discountable)

        estimated_names = set(
            Dish.objects.filter(cost_is_estimated=True).values_list("name", flat=True)
        )
        self.assertEqual(
            estimated_names,
            {
                "Вжух ролл с лососем",
                "Кактуги",
                "Кимчи",
                "Куриная грудка с картофельным пюре",
                "Набор Лайк",
                "Салат с печеной свеклой",
            },
        )

    def test_repeat_import_is_idempotent(self) -> None:
        first = import_pilot_catalog(self.branch)
        first_ids = list(Dish.objects.order_by("sku_code").values_list("id", flat=True))

        second = import_pilot_catalog(self.branch)
        second_ids = list(
            Dish.objects.order_by("sku_code").values_list("id", flat=True)
        )

        self.assertEqual(first.created_dishes, 77)
        self.assertEqual(second.created_dishes, 0)
        self.assertEqual(second.updated_dishes, 77)
        self.assertEqual(second.routes_created, 0)
        self.assertEqual(second.routes_updated, 77)
        self.assertEqual(first_ids, second_ids)
        self.assertEqual(Dish.objects.count(), 77)
        self.assertEqual(DishRoute.objects.count(), 77)

    def test_reimport_with_newer_effective_date_closes_prior_routes_cleanly(
        self,
    ) -> None:
        import_pilot_catalog(self.branch, effective_from=date(2024, 1, 1))
        rollover = import_pilot_catalog(self.branch, effective_from=date(2025, 1, 1))

        self.assertEqual(rollover.routes_created, 77)
        self.assertEqual(DishRoute.objects.filter(branch=self.branch).count(), 154)
        self.assertEqual(
            DishRoute.objects.filter(
                branch=self.branch, effective_to=date(2024, 12, 31)
            ).count(),
            77,
        )
        old_routes = resolve_branch_routes(self.branch, date(2024, 12, 31))
        new_routes = resolve_branch_routes(self.branch, date(2025, 1, 1))
        self.assertEqual(len(old_routes), 77)
        self.assertEqual(len(new_routes), 77)

    def test_all_77_imported_dishes_evaluate_with_half_up_rounding(self) -> None:
        import_pilot_catalog(self.branch)
        delivery_date = date(2026, 12, 6)
        routes = resolve_branch_routes(self.branch, delivery_date)
        dishes = list(Dish.objects.order_by("sku_code"))

        bento_fish = Dish.objects.get(name="Бенто Фиш")
        request_dishes = [
            {
                "sku": dish.sku_code,
                "workshop": routes[dish.sku_code].workshop_code,
                "price_kopecks": dish.price_kopecks,
                "cost_kopecks": dish.cost_kopecks,
                "popular": dish.sku_code == bento_fish.sku_code,
                "discountable": dish.discountable,
                "markdown_discount_bps": dish.markdown_discount_bps,
                "expires_at": "22:00",
            }
            for dish in dishes
        ]
        scenarios = [
            {
                "id": f"s{i:02d}",
                "demand": {
                    dish.sku_code: [0] * 11 + ([2] if dish.pk == bento_fish.pk else [1])
                    for dish in dishes
                },
            }
            for i in range(1, 21)
        ]
        options = [
            {
                "id": opt_id,
                "quantities": {
                    dish.sku_code: qty if dish.pk == bento_fish.pk else 1
                    for dish in dishes
                },
            }
            for opt_id, qty in (("lean", 1), ("balance", 2), ("stock", 3))
        ]

        evaluation = evaluate_orders(
            {
                "branch_id": self.branch.code,
                "delivery_date": delivery_date.isoformat(),
                "timezone": self.branch.timezone,
                "data_version": "pilot-77-v1",
                "opens_at": "10:00",
                "markdown_at": "21:00",
                "closes_at": "22:00",
                "interval_starts": [f"{hour:02d}:00" for hour in range(10, 22)],
                "dishes": request_dishes,
                "options": options,
                "scenarios": scenarios,
            }
        )

        self.assertEqual(
            list(evaluation["options"]["balance"]["workshops"].keys()),
            ["FACTORY", "TO_GO"],
        )
        # Bento Fish: 514.29 RUB -> 257.15 RUB/unit at 50% off -> 514.30 for 2 units.
        bento_metrics = evaluation["options"]["balance"]["dishes"][bento_fish.sku_code][
            "metrics"
        ]
        self.assertEqual(bento_metrics["mean_discount_sales"], "2.00")
        self.assertEqual(bento_metrics["mean_revenue_rub"], "514.3000")

    def test_management_command_imports_and_validates_arguments(self) -> None:
        out = StringIO()
        call_command(
            "import_pilot_catalog",
            branch="cli-branch",
            effective_from="2025-01-01",
            stdout=out,
        )
        self.assertIn("Imported 77 dishes (77 created, 0 updated", out.getvalue())

        repeat_out = StringIO()
        call_command(
            "import_pilot_catalog",
            branch="cli-branch",
            effective_from="2025-01-01",
            stdout=repeat_out,
        )
        self.assertIn("0 created, 77 updated", repeat_out.getvalue())

        with self.assertRaises(CommandError):
            call_command("import_pilot_catalog", csv_path="/nonexistent/catalog.csv")
        with self.assertRaises(CommandError):
            call_command("import_pilot_catalog", effective_from="2026-99-99")
