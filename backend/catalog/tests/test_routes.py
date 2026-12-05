"""PostgreSQL integration tests for dated workshop, warehouse, and 1C routing."""

from __future__ import annotations

from datetime import date

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from backend.catalog.models import Branch, Dish, DishRoute, Workshop
from backend.catalog.services import (
    MissingDishRouteError,
    resolve_dish_route,
)


class DatedDishRoutingTests(TestCase):
    def setUp(self) -> None:
        self.branch = Branch.objects.create(
            code="tukhachevskogo-31",
            name="Тухачевского, 31",
            timezone="Asia/Vladivostok",
        )
        self.other_branch = Branch.objects.create(
            code="okeansky-11",
            name="Океанский, 11",
            timezone="Asia/Vladivostok",
        )
        self.togo = Workshop.objects.create(
            code="TO_GO",
            name="Доставка-роллы",
            default_warehouse_1c="100 лет Вл-ку пр-кт, 129а (рс)",
        )
        self.pastry = Workshop.objects.create(
            code="PASTRY",
            name="Кондитерский цех",
            default_warehouse_1c="Чкалова, 5 (конд.цех)",
        )
        self.dish = Dish.objects.create(
            sku_code="SKU_001",
            name="Тестовый ролл",
            subcat="Роллы",
            price_kopecks=51429,
            cost_kopecks=17570,
            markdown_discount_bps=5000,
        )

    def test_dish_rejects_discount_bps_above_10000(self) -> None:
        with self.assertRaises(IntegrityError), transaction.atomic():
            Dish.objects.create(
                sku_code="SKU_BAD_DISC",
                name="Слишком большая скидка",
                subcat="Роллы",
                price_kopecks=10000,
                cost_kopecks=5000,
                markdown_discount_bps=10001,
            )

    def test_route_switches_cleanly_on_effective_date_including_third_workshop(
        self,
    ) -> None:
        DishRoute.objects.create(
            branch=self.branch,
            dish=self.dish,
            workshop=self.togo,
            warehouse_1c=self.togo.default_warehouse_1c,
            onec_nomenclature_code="1C-OLD-001",
            effective_from=date(2026, 1, 1),
            effective_to=date(2026, 6, 30),
        )
        DishRoute.objects.create(
            branch=self.branch,
            dish=self.dish,
            workshop=self.pastry,
            warehouse_1c=self.pastry.default_warehouse_1c,
            onec_nomenclature_code="1C-NEW-001",
            effective_from=date(2026, 7, 1),
            effective_to=None,
        )

        june_route = resolve_dish_route(self.branch, self.dish, date(2026, 6, 30))
        july_route = resolve_dish_route(self.branch, self.dish, date(2026, 7, 1))

        self.assertEqual(june_route.workshop_code, "TO_GO")
        self.assertEqual(june_route.warehouse_1c, "100 лет Вл-ку пр-кт, 129а (рс)")
        self.assertEqual(june_route.onec_nomenclature_code, "1C-OLD-001")

        self.assertEqual(july_route.workshop_code, "PASTRY")
        self.assertEqual(july_route.warehouse_1c, "Чкалова, 5 (конд.цех)")
        self.assertEqual(july_route.onec_nomenclature_code, "1C-NEW-001")

        with self.assertRaises(MissingDishRouteError):
            resolve_dish_route(self.branch, self.dish, date(2025, 12, 31))

        with self.assertRaises(MissingDishRouteError):
            resolve_dish_route(self.other_branch, self.dish, date(2026, 7, 1))

    def test_invalid_date_range_is_rejected_by_validation_and_postgresql(self) -> None:
        bad_route = DishRoute(
            branch=self.branch,
            dish=self.dish,
            workshop=self.togo,
            warehouse_1c=self.togo.default_warehouse_1c,
            onec_nomenclature_code="1C-BAD",
            effective_from=date(2026, 7, 10),
            effective_to=date(2026, 7, 9),
        )
        with self.assertRaises(ValidationError):
            bad_route.full_clean()

        with self.assertRaises(IntegrityError), transaction.atomic():
            bad_route.save()

    def test_overlapping_routes_are_rejected_by_clean_and_resolver(self) -> None:
        DishRoute.objects.create(
            branch=self.branch,
            dish=self.dish,
            workshop=self.togo,
            warehouse_1c=self.togo.default_warehouse_1c,
            onec_nomenclature_code="1C-A",
            effective_from=date(2026, 1, 1),
            effective_to=date(2026, 12, 31),
        )
        overlapping = DishRoute(
            branch=self.branch,
            dish=self.dish,
            workshop=self.pastry,
            warehouse_1c=self.pastry.default_warehouse_1c,
            onec_nomenclature_code="1C-B",
            effective_from=date(2026, 6, 1),
            effective_to=None,
        )
        with self.assertRaises(ValidationError):
            overlapping.full_clean()

        # PostgreSQL ExclusionConstraint blocks overlapping ranges even on bulk_create.
        with self.assertRaises(IntegrityError), transaction.atomic():
            DishRoute.objects.bulk_create([overlapping])
