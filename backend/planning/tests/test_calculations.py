from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import connections
from django.test import TestCase, TransactionTestCase

from backend.access import MANAGER, grant_role
from backend.adapters.onec import OneCSimulator
from backend.catalog.importer import import_pilot_catalog
from backend.catalog.models import Branch, Dish, DishRoute, Workshop
from backend.jobs.queue import process_next
from backend.orders import evaluate_orders
from backend.planning.calculations import ensure_plan_calculation
from backend.planning.models import (
    BranchOrderProfile,
    DailyPlan,
    DailySalesFact,
    PlanCalculation,
    PlanningEvent,
)
from backend.planning.services import ensure_daily_plan
from backend.planning.tasks import prepare_daily_plans_for_all_branches
from backend.storage.management.commands.seed_manager_demo import demo_routing
from backend.storage.models import (
    BranchManager,
    DraftCalculation,
    ForecastPublication,
    Order,
    TransferJob,
)

AS_OF = datetime.fromisoformat("2027-01-31T12:00:00+10:00")
DELIVERY_DATE = date(2027, 2, 1)


def _profile(branch: Branch, *, expiry_by_sku: dict[str, str] | None = None) -> None:
    BranchOrderProfile.objects.create(
        branch=branch,
        opens_at=time(10),
        closes_at=time(22),
        default_expires_at=time(22),
        expiry_by_sku=expiry_by_sku or {},
    )


def _history(branch: Branch, dishes: list[Dish]) -> None:
    DailySalesFact.objects.bulk_create(
        [
            DailySalesFact(
                branch=branch,
                dish=dish,
                sale_date=AS_OF.date() - timedelta(days=i),
                closed_at=AS_OF - timedelta(days=i, hours=-11),
                qty_received=quantity + 2,
                qty_full_price=quantity,
                qty_markdown=int(dish.discountable),
            )
            for i, quantity in enumerate([9] * 17 + [10, 12, 12], start=1)
            for dish in dishes
        ]
    )


class DailyCalculationTests(TestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        cls.branch = Branch.objects.create(code="plan-pilot", name="Pilot")
        cls.other = Branch.objects.create(code="unconfigured", name="Other")
        import_pilot_catalog(cls.branch, effective_from=AS_OF.date())
        cls.dishes = list(Dish.objects.order_by("sku_code"))
        cls.early_sku = next(dish.sku_code for dish in cls.dishes if not dish.popular)
        _profile(cls.branch, expiry_by_sku={cls.early_sku: "20:30"})
        _history(cls.branch, cls.dishes)

    def test_scheduled_run_freezes_three_options_for_the_77_pilot_dishes(self) -> None:
        result = prepare_daily_plans_for_all_branches(as_of_iso=AS_OF.isoformat())
        self.assertEqual(result["processed"], 2)
        self.assertEqual(result["calculated"], 1)
        self.assertEqual(
            result["unavailable"], {self.other.code: "missing_order_profile"}
        )
        calculation = PlanCalculation.objects.get(plan__branch=self.branch)
        self.assertEqual(calculation.plan.delivery_date, DELIVERY_DATE)
        request = calculation.inputs["request"]
        self.assertIn("20:30", request["interval_starts"])
        self.assertEqual(len(request["dishes"]), 77)
        self.assertEqual(len(request["scenarios"]), 20)
        self.assertEqual(len(request["options"]), 3)
        skus = {dish.sku_code for dish in self.dishes}
        self.assertTrue(
            all(set(option["quantities"]) == skus for option in request["options"])
        )
        self.assertEqual(
            {
                shop: len([d for d in request["dishes"] if d["workshop"] == shop])
                for shop in ("FACTORY", "TO_GO")
            },
            {"FACTORY": 46, "TO_GO": 31},
        )
        self.assertEqual(calculation.evaluation, evaluate_orders(request))
        self.assertIsNotNone(calculation.evaluation["recommended_id"])
        self.assertEqual(
            calculation.inputs["strategy"]["version"], "scenario-quantiles-v1"
        )

    @patch("django.utils.timezone.now", return_value=AS_OF)
    def test_history_plan_is_available_to_edit_and_confirm(self, _now) -> None:
        manager = get_user_model().objects.create_user(username="daily-manager")
        grant_role(manager, MANAGER)
        BranchManager.objects.create(user=manager, branch_id=self.branch.code)
        self.client.force_login(manager)
        url = f"/api/v1/branches/{self.branch.code}/plan"
        self.assertEqual(self.client.get(url).status_code, 409)

        DailySalesFact.objects.filter(
            branch=self.branch, dish__sku_code=self.early_sku
        ).update(qty_full_price=0, qty_markdown=0)
        first = prepare_daily_plans_for_all_branches(
            AS_OF.isoformat(), self.branch.code
        )
        self.assertEqual(
            first["unpublished"], {self.branch.code: "routing_unavailable"}
        )
        self.assertFalse(Order.objects.exists())
        calc = PlanCalculation.objects.get(plan__branch=self.branch)
        demo_routing(calc.plan, calc.inputs["catalog"]["workshops"])

        out = StringIO()
        call_command(
            "prepare_daily_plans",
            branch=self.branch.code,
            as_of=AS_OF.isoformat(),
            stdout=out,
        )
        self.assertIn(f"order_id={calc.plan_id}", out.getvalue())
        draft = DraftCalculation.objects.get()
        self.assertEqual(draft.pk, str(calc.pk))
        self.assertEqual(draft.inputs, calc.inputs["request"])
        self.assertEqual(draft.original, calc.evaluation)
        publication = ForecastPublication.objects.get(order=draft.order)
        result = calc.evaluation["options"][calc.evaluation["recommended_id"]]["total"]
        expected_sales = Decimal(result["mean_full_price_sales"]) + Decimal(
            result["mean_discount_sales"]
        )
        self.assertEqual(publication.sold_units, expected_sales)
        self.assertEqual(publication.as_of, AS_OF)
        self.assertEqual(publication.issued_at, AS_OF)
        self.assertEqual(publication.calculation_id, str(calc.pk))

        response = self.client.get(url)
        self.assertEqual(response.status_code, 200, response.content[:400])
        plan = response.json()
        self.assertEqual(plan["order"]["delivery_date"], "2027-02-01")
        self.assertEqual(len(plan["dishes"]), 77)
        periods = {period["days"]: period for period in plan["comparison_periods"]}
        self.assertEqual(set(periods), {1, 7, 30})
        self.assertEqual(periods[1]["demand_units_per_day"][self.early_sku], 0)
        self.assertIsNone(periods[30]["demand_units_per_day"][self.early_sku])
        self.assertIsNone(periods[1]["ordered_units_per_day"][self.early_sku])
        self.assertEqual(plan["data_mode"], "live")
        self.assertEqual(plan["scenario_count"], 20)
        items = {item["sku"]: item for item in plan["order"]["items"]}
        self.assertEqual(len(plan["order"]["items"]), 77)
        self.assertEqual(
            {sku: item["quantity"] for sku, item in items.items()},
            plan["order"]["quantities"],
        )
        for dish in self.dishes:
            item = items[dish.sku_code]
            self.assertEqual(item["category"], dish.subcat)
            self.assertEqual(item["price_kopecks"], dish.price_kopecks)
            self.assertEqual(item["cost_kopecks"], dish.cost_kopecks)
            self.assertEqual(
                item["option_quantity"],
                plan["options"][plan["option_id"]]["quantities"][dish.sku_code],
            )
            self.assertEqual(
                item["recommended_quantity"],
                plan["options"][plan["recommended_id"]]["quantities"][dish.sku_code],
            )

        original_item = items[self.early_sku]
        self.assertEqual(original_item["quantity"], 0)
        self.assertEqual(original_item["expires_at"], "20:30")
        order_url = f"/api/v1/orders/{plan['order']['order_id']}"
        edited_response = self.client.patch(
            order_url,
            {
                "version": plan["order"]["version"],
                "option_id": plan["option_id"],
                "quantities": {self.early_sku: 1},
            },
            content_type="application/json",
        )
        self.assertEqual(
            edited_response.status_code, 200, edited_response.content[:400]
        )
        edited = edited_response.json()
        self.assertEqual(edited["order"]["quantities"][self.early_sku], 1)
        self.assertEqual(edited["options"], plan["options"])
        self.assertEqual(edited["before"], plan["assessment"])
        self.assertEqual(
            edited["before_items"],
            {
                self.early_sku: {
                    "quantity": 0,
                    "assessment": original_item["assessment"],
                }
            },
        )
        revised_item = next(
            item for item in edited["order"]["items"] if item["sku"] == self.early_sku
        )
        self.assertEqual(revised_item["quantity"], 1)
        self.assertEqual(revised_item["option_quantity"], 0)
        self.assertEqual(revised_item["recommended_quantity"], 0)
        self.assertEqual(revised_item["assessment"]["mean_waste_units"], "1.00")
        self.assertFalse(TransferJob.objects.exists())

        DailySalesFact.objects.filter(branch=self.branch).update(qty_full_price=20_000)
        Dish.objects.filter(sku_code=self.early_sku).update(
            subcat="Новая категория", price_kopecks=10_000_000
        )
        again = prepare_daily_plans_for_all_branches(
            AS_OF.isoformat(), self.branch.code
        )
        self.assertEqual(again["drafts_ready"], 1)
        self.assertEqual(Order.objects.count(), 1)
        self.assertEqual(
            PlanCalculation.objects.filter(plan__branch=self.branch).count(), 1
        )
        self.assertEqual(self.client.get(url).json()["order"], edited["order"])
        self.assertEqual(ForecastPublication.objects.count(), 1)
        self.assertEqual(
            ForecastPublication.objects.get(order=draft.order).sold_units,
            expected_sales,
        )

        confirm = self.client.post(
            order_url + "/confirm",
            {"version": edited["order"]["version"]},
            content_type="application/json",
        )
        self.assertEqual(confirm.status_code, 202, confirm.content[:400])
        self.assertEqual(confirm.json()["items"], edited["order"]["items"])
        self.assertEqual(
            self.client.get(order_url).json()["items"], edited["order"]["items"]
        )
        with TemporaryDirectory() as directory:
            simulator = OneCSimulator(Path(directory) / "onec.sqlite")
            self.assertTrue(process_next(simulator))
            self.assertTrue(process_next(simulator))
            self.assertFalse(process_next(simulator))
        jobs = list(TransferJob.objects.all())
        self.assertEqual(len(jobs), 2)
        self.assertTrue(
            all(job.status == TransferJob.Status.REGISTERED for job in jobs)
        )
        expected = {
            sku: qty for sku, qty in edited["order"]["quantities"].items() if qty
        }
        actual = {
            line["sku"]: line["quantity"]
            for job in jobs
            for line in job.payload["lines"]
        }
        self.assertEqual(actual, expected)

    def test_publish_snapshot_saved_before_catalog_labels_were_stored(self) -> None:
        plan = ensure_daily_plan(self.branch, as_of=AS_OF).plan
        calc = ensure_plan_calculation(plan)
        original_catalog = calc.inputs.pop("catalog")
        calc.save(update_fields=["inputs"])
        demo_routing(plan, original_catalog["workshops"])

        result = prepare_daily_plans_for_all_branches(
            AS_OF.isoformat(), self.branch.code
        )

        self.assertEqual(result["drafts_ready"], 1)
        self.assertEqual(DraftCalculation.objects.get().catalog, original_catalog)

    def test_only_events_known_for_this_branch_and_delivery_enter_snapshot(
        self,
    ) -> None:
        for i, kind in enumerate(PlanningEvent.Kind.values):
            PlanningEvent.objects.create(
                branch=self.branch,
                delivery_date=DELIVERY_DATE,
                kind=kind,
                event_key=f"event-{i}",
                known_at=AS_OF,
                details={"revision": "at_cutoff"},
            )
        for branch, delivery, known, label in [
            (self.branch, DELIVERY_DATE, AS_OF - timedelta(minutes=1), "previous"),
            (self.branch, DELIVERY_DATE, AS_OF + timedelta(seconds=1), "after_cutoff"),
            (self.other, DELIVERY_DATE, AS_OF, "other_branch"),
            (self.branch, DELIVERY_DATE + timedelta(days=1), AS_OF, "other_date"),
        ]:
            PlanningEvent.objects.create(
                branch=branch,
                delivery_date=delivery,
                kind=PlanningEvent.Kind.WEATHER,
                event_key="event-0",
                known_at=known,
                details={"revision": label},
            )
        plan = ensure_daily_plan(self.branch, as_of=AS_OF).plan
        calculation = ensure_plan_calculation(plan)
        events = calculation.inputs["events"]
        self.assertEqual(
            {event["kind"] for event in events}, set(PlanningEvent.Kind.values)
        )
        self.assertEqual(
            {event["details"]["revision"] for event in events}, {"at_cutoff"}
        )
        self.assertEqual(len(events), 4)

    def test_command_retry_reuses_snapshot_after_history_or_catalog_changes(
        self,
    ) -> None:
        first_out = StringIO()
        call_command(
            "prepare_daily_plans",
            branch=self.branch.code,
            as_of=AS_OF.isoformat(),
            stdout=first_out,
        )
        first = PlanCalculation.objects.get(plan__branch=self.branch)
        self.assertIn(f"calculation_id={first.pk}", first_out.getvalue())
        original = deepcopy(first.inputs)
        DailySalesFact.objects.filter(branch=self.branch).update(qty_full_price=20_000)
        Dish.objects.update(price_kopecks=100)
        PlanningEvent.objects.create(
            branch=self.branch,
            delivery_date=DELIVERY_DATE,
            kind=PlanningEvent.Kind.HOLIDAY,
            event_key="added_after_calculation",
            known_at=AS_OF + timedelta(minutes=5),
            details={},
        )
        second_out = StringIO()
        call_command(
            "prepare_daily_plans",
            branch=self.branch.code,
            as_of=(AS_OF + timedelta(hours=1)).isoformat(),
            stdout=second_out,
        )
        self.assertIn(f"calculation_id={first.pk}", second_out.getvalue())
        again = PlanCalculation.objects.get(plan__branch=self.branch)
        self.assertEqual(again.pk, first.pk)
        self.assertEqual(again.inputs, original)
        self.assertEqual(again.evaluation, first.evaluation)
        self.assertEqual(again.plan.as_of, AS_OF)

    def test_missing_history_leaves_plan_retryable_with_original_as_of(self) -> None:
        DailySalesFact.objects.filter(branch=self.branch).delete()
        result = prepare_daily_plans_for_all_branches(
            as_of_iso=AS_OF.isoformat(), branch_code=self.branch.code
        )
        self.assertEqual(
            result["unavailable"], {self.branch.code: "missing_sales_history"}
        )
        self.assertFalse(PlanCalculation.objects.exists())
        _history(self.branch, self.dishes)
        retry = prepare_daily_plans_for_all_branches(
            as_of_iso=(AS_OF + timedelta(hours=1)).isoformat(),
            branch_code=self.branch.code,
        )
        self.assertEqual(retry["calculated"], 1)
        self.assertEqual(PlanCalculation.objects.get().plan.as_of, AS_OF)

    def test_missing_popular_history_is_saved_as_unknown(self) -> None:
        sku = next(dish.sku_code for dish in self.dishes if dish.popular)
        DailySalesFact.objects.filter(branch=self.branch, dish__sku_code=sku).delete()
        plan = ensure_daily_plan(self.branch, as_of=AS_OF).plan
        calculation = ensure_plan_calculation(plan)
        self.assertIsNone(calculation.evaluation["recommended_id"])
        for option in calculation.evaluation["options"].values():
            self.assertIn(sku, option["unknown_risk_skus"])
            self.assertIsNone(option["dishes"][sku]["shortage_count"])

    def test_confirmed_plan_is_not_calculated(self) -> None:
        plan = ensure_daily_plan(self.branch, as_of=AS_OF).plan
        plan.status = DailyPlan.Status.CONFIRMED
        plan.save(update_fields=["status"])
        result = prepare_daily_plans_for_all_branches(
            as_of_iso=AS_OF.isoformat(), branch_code=self.branch.code
        )
        self.assertEqual(result["unavailable"], {self.branch.code: "plan_confirmed"})
        self.assertFalse(PlanCalculation.objects.exists())


class ConcurrentDailyCalculationTests(TransactionTestCase):
    def test_parallel_runs_share_one_calculation(self) -> None:
        branch = Branch.objects.create(code="concurrent-pick", name="Concurrent")
        _profile(branch)
        workshop = Workshop.objects.create(
            code="TO_GO", name="Rolls", default_warehouse_1c="demo"
        )
        dish = Dish.objects.create(
            sku_code="roll",
            name="Roll",
            subcat="Rolls",
            price_kopecks=30000,
            cost_kopecks=15000,
            popular=True,
        )
        DishRoute.objects.create(
            branch=branch,
            dish=dish,
            workshop=workshop,
            warehouse_1c="demo",
            onec_nomenclature_code="roll",
            effective_from=AS_OF.date(),
        )
        _history(branch, [dish])
        plan = ensure_daily_plan(branch, as_of=AS_OF).plan
        barrier = Barrier(2)

        def run():
            try:
                barrier.wait(timeout=5)
                return ensure_plan_calculation(plan).pk
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = [pool.submit(run) for _ in range(2)]
            self.assertEqual(first.result(timeout=10), second.result(timeout=10))
        self.assertEqual(PlanCalculation.objects.filter(plan=plan).count(), 1)
