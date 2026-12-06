"""Browser-style requests against the seeded branch, session and real draft store."""

import os
from datetime import timedelta
from decimal import Decimal
from io import StringIO
from secrets import token_urlsafe
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client, TestCase
from django.utils import timezone

from backend.catalog.models import Branch, Dish
from backend.storage.models import BranchManager, Order, TransferJob

SESSION = "/api/v1/session"
PLAN = "/api/v1/branches/demo/plan"


class ManagerFlowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.password = token_urlsafe()
        with patch.dict(os.environ, DEMO_PASSWORD=cls.password):
            call_command("seed_manager_demo", stdout=StringIO())
        cls.manager = get_user_model().objects.get(username="demo-manager")

    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)
        self.client.force_login(self.manager)
        self.plan = self.client.get(PLAN).json()
        self.url = "/api/v1/orders/" + self.plan["order"]["order_id"]
        self.sku = next(d["sku"] for d in self.plan["dishes"] if d["popular"])

    def write(self, method, url, body):
        return getattr(self.client, method)(
            url,
            body,
            content_type="application/json",
            HTTP_X_CSRFTOKEN=self.client.cookies["csrftoken"].value,
        )

    def edit(self, quantities, version=1, option="balance"):
        return self.write(
            "patch",
            self.url,
            {"version": version, "option_id": option, "quantities": quantities},
        )

    def test_all_lines_and_rounding(self):
        items = self.plan["order"]["items"]
        self.assertEqual(len(items), 77)
        self.assertEqual(
            {i["sku"]: i["quantity"] for i in items}, self.plan["order"]["quantities"]
        )
        self.assertEqual(sum(i["cost_is_estimated"] for i in items), 6)
        self.assertEqual(sum(i["markdown_discount_bps"] == 0 for i in items), 8)
        odd = 0
        for item in items:
            self.assertTrue(item["name"] and item["category"] and item["workshop_name"])
            self.assertEqual(item["quantity"], item["option_quantity"])
            self.assertEqual(item["expires_at"], "22:00")
            if item["markdown_discount_bps"]:
                odd += item["price_kopecks"] % 2
                self.assertEqual(item["markdown_at"], "21:00")
                self.assertEqual(
                    item["markdown_price_kopecks"], (item["price_kopecks"] + 1) // 2
                )
            else:
                self.assertIsNone(item["markdown_price_kopecks"])
                self.assertIsNone(item["markdown_at"])
            metrics = item["assessment"]
            self.assertEqual(
                Decimal(metrics["batch_cost_rub"]) * 100,
                item["cost_kopecks"] * item["quantity"],
            )
            self.assertEqual(
                sum(
                    Decimal(metrics[k])
                    for k in (
                        "mean_full_price_sales",
                        "mean_discount_sales",
                        "mean_waste_units",
                    )
                ),
                item["quantity"],
            )
        self.assertEqual(odd, 25)
        for key in ("mean_revenue_rub", "mean_margin_rub", "mean_waste_cost_rub"):
            self.assertEqual(
                sum(Decimal(i["assessment"][key]) for i in items),
                Decimal(self.plan["assessment"][key]),
            )

    def test_login_csrf_logout(self):
        self.client = Client(enforce_csrf_checks=True)
        self.assertEqual(self.client.get(PLAN).status_code, 401)
        self.assertEqual(self.client.get(SESSION).json()["branches"], [])
        body = {"username": "demo-manager", "password": self.password}
        login = SESSION + "/login"
        self.assertEqual(
            self.client.post(login, body, content_type="application/json").status_code,
            403,
        )
        token = self.client.cookies["csrftoken"].value
        response = self.write("post", login, body)
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(token, self.client.cookies["csrftoken"].value)
        self.assertEqual(response.json()["branches"][0]["branch_id"], "demo")
        self.assertEqual(
            self.client.patch(
                self.url, {}, content_type="application/json"
            ).status_code,
            403,
        )
        self.assertEqual(self.write("post", SESSION + "/logout", {}).status_code, 200)
        self.assertEqual(self.client.get(PLAN).status_code, 401)

    def test_plan_edit_confirm_replay(self):
        self.assertEqual(self.plan, self.client.get(PLAN).json())
        self.assertEqual(self.plan["recommended_id"], "balance")
        self.assertEqual(len(self.plan["dishes"]), 77)
        self.assertEqual(sum(d["cost_is_estimated"] for d in self.plan["dishes"]), 6)
        self.assertEqual(Order.objects.count(), 1)
        self.assertFalse(TransferJob.objects.exists())
        response = self.edit({self.sku: 8})
        self.assertEqual(response.status_code, 200, response.content[:300])
        edited = response.json()
        self.assertEqual(edited["order"]["version"], 2)
        self.assertEqual(edited["before"]["shortages"][self.sku], 2)
        self.assertEqual(edited["assessment"]["shortages"][self.sku], 3)
        self.assertEqual(edited["last_edit"]["before_version"], 1)
        self.assertEqual(edited["last_edit"]["before_assessment"], edited["before"])
        self.assertIn(f"shortage_limit_exceeded:{self.sku}", edited["warnings"])
        self.assertNotIn(
            f"shortage_limit_exceeded:{self.sku}",
            edited["last_edit"]["before_warnings"],
        )
        self.assertTrue(edited["assessment"]["requires_reason"])
        self.assertEqual(edited["options"], self.plan["options"])
        self.assertEqual(set(edited["before_items"]), {self.sku})
        old = edited["before_items"][self.sku]
        self.assertEqual(old["quantity"], 9)
        self.assertEqual(old["assessment"]["risk_status"], "within_limit")
        self.assertEqual(old["assessment"]["shortage_rate"], "0.10")
        items = edited["order"]["items"]
        hit = next(i for i in items if i["sku"] == self.sku)
        self.assertEqual(
            (hit["quantity"], hit["option_quantity"], hit["recommended_quantity"]),
            (8, 9, 9),
        )
        self.assertEqual(hit["assessment"]["risk_status"], "above_limit")
        self.assertEqual(hit["assessment"]["shortage_rate"], "0.15")
        self.assertEqual(self.edit({self.sku: 9}).status_code, 409)
        confirm = self.url + "/confirm"
        self.assertEqual(self.write("post", confirm, {"version": 2}).status_code, 422)
        body = {"version": 2, "reason": "Мероприятие отменено"}
        accepted = self.write("post", confirm, body)
        self.assertEqual(accepted.status_code, 202)
        self.assertEqual(accepted.json()["items"], items)
        Dish.objects.filter(sku_code=self.sku).update(price_kopecks=1, name="Изменено")
        repeated = self.write("post", confirm, body)
        self.assertEqual(repeated.status_code, 200)
        self.assertEqual(repeated.json()["items"], items)
        self.assertEqual(self.client.get(self.url).json()["items"], items)
        with patch(
            "django.utils.timezone.now", return_value=timezone.now() + timedelta(days=1)
        ):
            saved = self.client.get(self.url + "/plan")
            self.assertEqual(saved.status_code, 200)
            self.assertEqual(saved.json()["order"]["items"], items)
            self.assertEqual(saved.json()["last_edit"], edited["last_edit"])
            self.assertEqual(saved.json()["delivery_time"], edited["delivery_time"])
        self.assertEqual(TransferJob.objects.count(), 2)
        self.assertEqual(self.edit({self.sku: 9}, 2).status_code, 409)
        self.assertEqual(
            self.client.get(PLAN).json()["order"], self.client.get(self.url).json()
        )
        with patch.dict(os.environ, DEMO_PASSWORD=self.password):
            call_command("seed_manager_demo", stdout=StringIO())
        self.assertEqual(Order.objects.get().quantities[self.sku], 8)

    def test_zero_omitted_and_switch(self):
        first = self.edit({self.sku: 0}).json()
        other = next(d["sku"] for d in self.plan["dishes"] if not d["popular"])
        second = self.edit({other: 1}, 2).json()
        self.assertEqual(second["order"]["quantities"][self.sku], 0)
        self.assertEqual(second["before"], first["assessment"])
        zero = next(i for i in second["order"]["items"] if i["sku"] == self.sku)
        self.assertEqual(zero["quantity"], 0)
        self.assertEqual(zero["assessment"]["batch_cost_rub"], "0.0000")
        self.assertNotIn(self.sku, second["before_items"])
        third = self.edit({}, 3, "stock").json()
        self.assertEqual(third["before_items"][self.sku]["quantity"], 0)
        hit = next(i for i in third["order"]["items"] if i["sku"] == self.sku)
        self.assertEqual(hit["quantity"], hit["option_quantity"])
        self.assertNotEqual(hit["option_quantity"], hit["recommended_quantity"])
        self.assertEqual(
            third["order"]["quantities"], self.plan["options"]["stock"]["quantities"]
        )
        self.assertEqual(self.client.get(PLAN).json()["option_id"], "stock")

    def test_bad_input_and_access(self):
        for n in (-1, 1.2, True, "1", None, 2**53):
            self.assertEqual(self.edit({self.sku: n}).status_code, 422)
        self.assertEqual(self.edit({"invalid": 1}).status_code, 422)
        self.assertEqual(Order.objects.get().version, 1)
        zero = self.edit(dict.fromkeys(self.plan["order"]["quantities"], 0))
        self.assertEqual(zero.status_code, 200)
        self.assertEqual(zero.json()["order"]["version"], 2)
        self.assertFalse(any(zero.json()["order"]["quantities"].values()))
        self.assertIsNone(zero.json()["delivery_time"])
        blocked = self.write("post", self.url + "/confirm", {"version": 2})
        self.assertEqual(
            (blocked.status_code, blocked.json()["code"]), (422, "empty_order")
        )
        self.assertFalse(TransferJob.objects.exists())
        branch = Branch.objects.create(name="Waiting", code="waiting")
        BranchManager.objects.create(branch_id=branch.code, user=self.manager)
        waiting = self.client.get("/api/v1/branches/waiting/plan")
        self.assertEqual(
            (waiting.status_code, waiting.json()["code"]), (409, "plan_not_ready")
        )
        BranchManager.objects.filter(branch_id="demo").delete()
        self.assertEqual(self.client.get(PLAN).status_code, 403)
        self.assertEqual(self.client.get(self.url + "/plan").status_code, 403)
        self.assertEqual(self.edit({self.sku: 8}).status_code, 403)

    def test_disabled_branch_blocks_direct_order_access(self):
        Branch.objects.filter(code="demo").update(is_active=False)
        self.assertEqual(self.client.get(SESSION).json()["branches"], [])
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.edit({self.sku: 8}).status_code, 403)
        self.assertEqual(
            self.write("post", self.url + "/confirm", {"version": 1}).status_code, 403
        )

    def test_unknown_and_elevated_are_independent(self):
        with patch.dict(os.environ, DEMO_PASSWORD=self.password):
            call_command(
                "seed_manager_demo",
                branch="demo-unknown",
                unknown_risk=True,
                stdout=StringIO(),
            )
        p = self.client.get("/api/v1/branches/demo-unknown/plan").json()
        self.assertIsNone(p["recommended_id"])
        unknown = next(i for i in p["order"]["items"] if i["sku"] == self.sku)
        self.assertIsNone(unknown["recommended_quantity"])
        self.assertIsNone(unknown["assessment"]["shortage_rate"])
        self.assertIsNone(unknown["assessment"]["shortage_count"])
        self.assertEqual(unknown["assessment"]["risk_status"], "unknown")
        self.assertIsNone(p["assessment"]["shortages"][self.sku])
        self.url = "/api/v1/orders/" + p["order"]["order_id"]
        edited = self.edit({}, option="lean").json()
        self.assertTrue(edited["assessment"]["requires_reason"])
        self.assertTrue(edited["assessment"]["requires_unknown_risk_reason"])
        confirm = self.url + "/confirm"
        body = {"version": 2, "reason": "Меньше спрос"}
        response = self.write("post", confirm, body)
        self.assertEqual(response.json()["code"], "unknown_risk_reason_required")
        self.assertEqual(
            self.write(
                "post", confirm, {**body, "unknown_risk_reason": "Новинка"}
            ).status_code,
            202,
        )

    def test_empty_workshop_produces_no_job(self):
        patch = {
            d["sku"]: 0 for d in self.plan["dishes"] if d["workshop_id"] == "TO_GO"
        }
        edited = self.edit(patch)
        self.assertEqual(edited.status_code, 200)
        response = self.write(
            "post",
            self.url + "/confirm",
            {"version": 2, "reason": "Проверка заказа одного цеха"},
        )
        self.assertEqual(response.status_code, 202)
        self.assertEqual(
            [s["workshop_id"] for s in response.json()["submissions"]], ["FACTORY"]
        )
