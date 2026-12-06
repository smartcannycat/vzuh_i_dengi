from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TransactionTestCase

from backend.access import MANAGER, grant_role
from backend.adapters.onec import OneCSimulator
from backend.catalog.importer import import_pilot_catalog
from backend.catalog.models import Branch, DishRoute
from backend.planning.models import DailyPlan
from backend.planning.services import ensure_daily_plan
from backend.service.confirmation import (
    OrderRejection,
    create_plan_draft,
    replace_draft,
)
from backend.storage.models import BranchManager, DeliveryRouting, TransferJob
from backend.storage.snapshots import restore_route


class CatalogPlanConfirmationTests(TransactionTestCase):
    def setUp(self):
        clock = datetime.fromisoformat("2027-01-31T12:00:00+10:00")
        self.enterContext(patch("django.utils.timezone.now", return_value=clock))
        self.branch = Branch.objects.create(code="demo-catalog", name="Demo branch")
        import_pilot_catalog(self.branch, effective_from=clock.date())
        self.plan = ensure_daily_plan(self.branch, as_of=clock).plan
        self.manager = get_user_model().objects.create_user(
            username="catalog-plan-manager"
        )
        grant_role(self.manager, MANAGER)
        BranchManager.objects.create(user=self.manager, branch_id=self.branch.code)
        self.catalog = {
            route.dish.sku_code: route
            for route in DishRoute.objects.filter(branch=self.branch).select_related(
                "dish", "workshop"
            )
        }
        DeliveryRouting.objects.create(
            branch_id=self.branch.code,
            delivery_date=self.plan.delivery_date,
            routes=[],
            workshop_headers={
                workshop: {
                    "organization_ref": "DEMO-ORG",
                    "recipient_warehouse_ref": "DEMO-BRANCH-WH",
                    "purpose_ref": "DEMO-SALES",
                    "unit_ref": "DEMO-PORTION",
                    "delivery_time": "10:00",
                }
                for workshop in ("FACTORY", "TO_GO")
            },
            submission_windows={
                workshop: {
                    "opens_at": "2027-01-31T10:00:00+10:00",
                    "closes_at": "2027-01-31T14:00:00+10:00",
                }
                for workshop in ("FACTORY", "TO_GO")
            },
        )
        self.client.force_login(self.manager)

    def draft(self):
        return create_plan_draft(
            self.plan.pk,
            self.manager,
            version=1,
            calculation_id="DEMO-ASSESSMENT",
            quantities=dict.fromkeys(self.catalog, 1),
            popular_risk_cases={
                sku: 2 for sku, route in self.catalog.items() if route.dish.popular
            },
        )

    def test_pilot_catalog_plan_registers_confirmed_documents(self):
        draft = self.draft()
        sku = next(iter(self.catalog))
        edited = replace_draft(
            draft.pk,
            self.manager,
            version=1,
            calculation_id=draft.calculation_id,
            quantities={**draft.quantities, sku: 3},
            reviewed_routes={
                sku: restore_route(data) for sku, data in draft.reviewed_routes.items()
            },
            popular_risk_cases=draft.popular_risk_cases,
        )
        self.plan.refresh_from_db()
        self.assertEqual(self.plan.version, 2)
        url = f"/api/v1/orders/{draft.pk}/confirm"
        self.assertEqual(
            self.client.post(
                url, {"version": 1}, content_type="application/json"
            ).status_code,
            409,
        )
        response = self.client.post(
            url, {"version": edited.version}, content_type="application/json"
        )
        self.assertEqual(response.status_code, 202, response.content)
        self.plan.refresh_from_db()
        self.assertEqual(self.plan.status, DailyPlan.Status.CONFIRMED)
        self.assertEqual(response.json()["delivery_date"], "2027-02-01")
        with TemporaryDirectory() as directory:
            simulator_path = Path(directory) / "onec.sqlite"
            call_command("run_onec_worker", database_file=simulator_path, once=True)
            simulator = OneCSimulator(simulator_path)
            result = {}
            for job in TransferJob.objects.filter(order=draft):
                self.assertEqual(job.status, TransferJob.Status.REGISTERED)
                document = simulator.find(str(job.pk))
                self.assertEqual(document.payload, job.payload)
                result[job.workshop_id] = len(document.payload["lines"])
                for line in document.payload["lines"]:
                    route = self.catalog[line["sku"]]
                    self.assertEqual(line["item_ref"], route.onec_nomenclature_code)
                    self.assertEqual(
                        document.payload["sender_warehouse_ref"], route.warehouse_1c
                    )
                    self.assertEqual(line["quantity"], edited.quantities[line["sku"]])
            self.assertEqual(result, {"FACTORY": 46, "TO_GO": 31})

    def test_catalog_route_change_blocks_confirmation(self):
        draft = self.draft()
        route = next(iter(self.catalog.values()))
        route.onec_nomenclature_code = "CHANGED"
        route.save(update_fields=["onec_nomenclature_code"])
        response = self.client.post(
            f"/api/v1/orders/{draft.pk}/confirm",
            {"version": 1},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "route_changed")
        self.plan.refresh_from_db()
        self.assertEqual(self.plan.status, DailyPlan.Status.DRAFT)
        self.assertFalse(TransferJob.objects.exists())

    def test_materializing_a_second_order_for_same_plan_is_rejected(self):
        self.draft()
        with self.assertRaisesRegex(OrderRejection, "draft_exists"):
            self.draft()
