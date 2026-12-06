"""Check the portable specification against Ninja, the calculator and HTTP."""

import json
from copy import deepcopy
from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, SimpleTestCase, TestCase
from pydantic import ValidationError

from backend.access import MANAGER, grant_role
from backend.api.analytics import (
    AnalyticsOverview,
    AnalyticsProductDeliveries,
    AnalyticsProductDetail,
    AnalyticsProducts,
    AnalyticsRecommendations,
)
from backend.api.order_dates import OrderDateList
from backend.api.orders import ConfirmRequest, OrderResponse
from backend.api.plan_estimates import PlanEstimates
from backend.api.plans import (
    Assessment,
    DemandFactorRequest,
    DemandFactorResponse,
    OrderScreenPatchResponse,
    OrderScreenResponse,
    PatchRequest,
)
from backend.api.reconciliation import (
    BranchReconciliationResponse,
    OrderReconciliationResponse,
)
from backend.config.urls import api
from backend.orders import evaluate_orders
from backend.storage.models import (
    BranchManager,
    DeliveryRouting,
    DraftCalculation,
    Order,
)
from backend.storage.snapshots import route_snapshot
from backend.tests.example import example_request, shared_order_fixture
from backend.tests.onec_example import example_order

SPEC = json.loads(
    (Path(__file__).parents[1] / "api" / "manager-v1.json").read_text(encoding="utf-8")
)
EXAMPLES = {k: v["value"] for k, v in SPEC["components"]["examples"].items()}


class ContractTests(SimpleTestCase):
    def test_live_schemas(self):
        live = api.get_openapi_schema()
        schemas = SPEC["components"]["schemas"]
        for name in (
            "OrderResponse",
            "ConfirmRequest",
            "RejectionResponse",
            "SubmissionResponse",
            "SessionInfo",
            "Credentials",
            "BranchInfo",
            "CreateManagerRequest",
            "AssignBranchesRequest",
            "ManagerAccount",
        ):
            self.assertEqual(schemas[name], live["components"]["schemas"][name])
        for model in (
            OrderScreenResponse,
            OrderScreenPatchResponse,
            PatchRequest,
            OrderReconciliationResponse,
            BranchReconciliationResponse,
            AnalyticsOverview,
            AnalyticsProducts,
            AnalyticsProductDetail,
            AnalyticsProductDeliveries,
            AnalyticsRecommendations,
            OrderDateList,
            DemandFactorRequest,
            DemandFactorResponse,
        ):
            schema = model.model_json_schema(
                ref_template="#/components/schemas/{model}"
            )
            for name, definition in schema.pop("$defs", {}).items():
                self.assertEqual(schemas[name], definition)
            self.assertEqual(schemas[model.__name__], schema)

        for path, actions in SPEC["paths"].items():
            for method, action in actions.items():
                actual = live["paths"].get(path, {}).get(method)
                self.assertEqual(
                    action["x-status"] == "implemented", actual is not None
                )
                if actual is None:
                    continue
                # Ninja omits framework errors from OpenAPI. Check its declared
                # responses are still covered by the portable union types.
                for status, response in actual["responses"].items():
                    media = action["responses"][str(status)]["content"][
                        "application/json"
                    ]
                    documented = media["schema"]
                    self.assertIn(
                        response["content"]["application/json"]["schema"],
                        documented.get("oneOf", [documented]),
                    )
                if "requestBody" in actual:
                    self.assertEqual(
                        actual["requestBody"]["content"]["application/json"]["schema"],
                        action["requestBody"]["content"]["application/json"]["schema"],
                    )

    def test_screen_shortage_counts_demand_after_markdown(self):
        request = example_request()
        sku = "roll"
        for scenario in request["scenarios"]:
            scenario["demand"][sku] = [0] * (len(request["interval_starts"]) - 1) + [2]
        request["options"][0]["quantities"][sku] = 0
        result = evaluate_orders(request)["options"][request["options"][0]["id"]]
        context = {
            "opening_stock": dict.fromkeys(
                (dish["sku"] for dish in request["dishes"]), 0
            ),
            "delivery_times_by_workshop": dict.fromkeys(
                (dish["workshop"] for dish in request["dishes"]), request["opens_at"]
            ),
        }
        expanded = PlanEstimates(request, context).assessment(result)
        self.assertEqual(expanded.shortages[sku], 0)
        self.assertEqual(expanded.dish_estimates[sku].mean_shortage_units, 2)
        self.assertEqual(
            Decimal(expanded.mean_potential_revenue_rub),
            Decimal(expanded.mean_revenue_rub)
            + Decimal(expanded.mean_lost_revenue_rub),
        )

        context["opening_stock"].pop(sku)
        unknown = PlanEstimates(request, context).assessment(result)
        self.assertIsNone(unknown.dish_estimates[sku].mean_shortage_units)
        self.assertIsNone(unknown.mean_lost_revenue_rub)

    def test_request_examples_and_strict_quantities(self):
        for name in ("edit", "switch"):
            PatchRequest.model_validate(EXAMPLES[name])
        for name in ("confirm", "bothReasons", "repeat"):
            ConfirmRequest.model_validate(EXAMPLES[name])
        for invalid in (-1, 0.5, "8", True, None):
            with self.subTest(invalid=invalid), self.assertRaises(ValidationError):
                PatchRequest(
                    version=1, option_id="balance", quantities={"roll": invalid}
                )
        body = PatchRequest(version=1, option_id="balance", quantities={"roll": 0})
        self.assertEqual(body.quantities, {"roll": 0})
        with self.assertRaises(ValidationError):
            PatchRequest.model_validate({**EXAMPLES["edit"], "assessment": {}})

    def test_calculated_examples(self):
        plan = OrderScreenResponse.model_validate(EXAMPLES["plan"])
        edited = OrderScreenPatchResponse.model_validate(EXAMPLES["edited"])
        fixture = shared_order_fixture()
        for key in (
            "order_id",
            "branch_id",
            "calculation_id",
            "version",
            "order_date",
            "delivery_date",
            "timezone",
        ):
            self.assertEqual(EXAMPLES["plan"]["order"][key], fixture[key])
        request = example_request()
        initial = evaluate_orders(request)
        self.assertEqual(plan.recommended_id, initial["recommended_id"])
        self.assertEqual(plan.reason_code, initial["reason_code"])
        self.assertEqual(plan.options, edited.options)
        for code, result in initial["options"].items():
            option = getattr(plan.options, code)
            self.assertEqual(option.quantities, fixture["options"][code]["quantities"])
            self.assertEqual(
                Assessment.model_validate(option.assessment.model_dump()),
                Assessment.from_result(result),
            )
        self.assertEqual(plan.assessment, plan.options.balance.assessment)
        self.assertEqual(edited.before, plan.assessment)
        self.assertEqual(edited.order.version, plan.order.version + 1)
        self.assertEqual(edited.order.calculation_id, plan.order.calculation_id)
        balance = next(o for o in request["options"] if o["id"] == "balance")
        balance["quantities"].update(EXAMPLES["edit"]["quantities"])
        self.assertEqual(edited.order.quantities, balance["quantities"])
        result = evaluate_orders(request)["options"]["balance"]
        self.assertEqual(
            Assessment.model_validate(edited.assessment.model_dump()),
            Assessment.from_result(result),
        )

        request["dishes"][1].update(
            popular=True, availability_known=False, cost_kopecks=None
        )
        results = evaluate_orders(request)["options"]
        self.assertEqual(
            Assessment.from_result(results["balance"]).model_dump(),
            EXAMPLES["bothRisks"],
        )
        unknown = Assessment.from_result(results["stock"])
        self.assertTrue(unknown.requires_unknown_risk_reason)
        self.assertFalse(unknown.requires_reason)


class HttpContractTests(TestCase):
    def test_read_confirm_and_replay_shared_example(self):
        draft = EXAMPLES["edited"]["order"]
        manager = get_user_model().objects.create_user(username="manager")
        grant_role(manager, MANAGER)
        BranchManager.objects.create(user=manager, branch_id=draft["branch_id"])
        _, _, routes = example_order()
        reviewed = {
            sku: route_snapshot(
                replace(
                    routes[item],
                    sku=sku,
                    branch_id=draft["branch_id"],
                    delivery_date=date.fromisoformat(draft["delivery_date"]),
                )
            )
            for sku, item in (("roll", "SKU_057"), ("sandwich", "SKU_043"))
        }
        DeliveryRouting.objects.create(
            branch_id=draft["branch_id"],
            delivery_date=draft["delivery_date"],
            routes=list(reviewed.values()),
            submission_windows=EXAMPLES["plan"]["submission_windows"],
        )
        order = Order.objects.create(
            id=draft["order_id"],
            assessment_version=draft["version"],
            reviewed_routes=reviewed,
            popular_risk_cases=EXAMPLES["edited"]["assessment"]["shortages"],
            **{
                k: v
                for k, v in draft.items()
                if k not in ("order_id", "submissions", "status", "items")
            },
        )
        url = f"/api/v1/orders/{order.pk}"
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.get(url).status_code, 401)
        now = datetime.fromisoformat(EXAMPLES["queued"]["confirmed_at"])
        with patch("django.utils.timezone.now", return_value=now):
            client.force_login(manager)
            legacy = client.get(url).json()["items"][0]
            self.assertEqual(legacy["quantity"], 8)
            self.assertEqual(legacy["workshop_id"], "TO_GO")
            self.assertIsNone(legacy["assessment"])
            self.assertIsNone(legacy["price_kopecks"])
            missing = client.get(url + "/plan")
            self.assertEqual(
                (missing.status_code, missing.json()["code"]),
                (409, "plan_snapshot_unavailable"),
            )

            inputs = example_request()
            revised = deepcopy(inputs)
            next(o for o in revised["options"] if o["id"] == "balance")[
                "quantities"
            ] = draft["quantities"]
            categories = {"roll": "Роллы", "sandwich": "Сэндвичи"}
            DraftCalculation.objects.create(
                id=order.calculation_id,
                order=order,
                version=order.version,
                option_id="balance",
                inputs=inputs,
                original=evaluate_orders(inputs),
                current=evaluate_orders(revised)["options"]["balance"],
                catalog={
                    "workshops": EXAMPLES["plan"]["workshops"],
                    "dishes": [
                        {**d, "category": categories[d["sku"]]}
                        for d in EXAMPLES["plan"]["dishes"]
                    ],
                },
            )
            self.assertEqual(client.get(url).json(), EXAMPLES["draft"])
            for body, status, expected in (
                ({"version": 1}, 409, "stale"),
                (EXAMPLES["repeat"], 422, "reasonRequired"),
                (EXAMPLES["confirm"], 202, "queued"),
                (EXAMPLES["repeat"], 200, "queued"),
            ):
                response = client.post(
                    url + "/confirm",
                    body,
                    content_type="application/json",
                    headers={"X-CSRFToken": client.cookies["csrftoken"].value},
                )
                self.assertEqual(response.status_code, status, response.content)
                self.assertEqual(response.json(), EXAMPLES[expected])
        self.assertEqual(order.submissions.count(), 2)
        OrderResponse.model_validate(EXAMPLES["partial"])
