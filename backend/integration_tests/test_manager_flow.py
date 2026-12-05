"""Browser-style requests against the seeded branch, session and real draft store."""

import os
from io import StringIO
from secrets import token_urlsafe
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client, TestCase

from backend.catalog.models import Branch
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
        self.assertTrue(edited["assessment"]["requires_reason"])
        self.assertEqual(edited["options"], self.plan["options"])
        self.assertEqual(self.edit({self.sku: 9}).status_code, 409)
        confirm = self.url + "/confirm"
        self.assertEqual(self.write("post", confirm, {"version": 2}).status_code, 422)
        body = {"version": 2, "reason": "Мероприятие отменено"}
        self.assertEqual(self.write("post", confirm, body).status_code, 202)
        self.assertEqual(self.write("post", confirm, body).status_code, 200)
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
        third = self.edit({}, 3, "stock").json()
        self.assertEqual(
            third["order"]["quantities"], self.plan["options"]["stock"]["quantities"]
        )
        self.assertEqual(self.client.get(PLAN).json()["option_id"], "stock")

    def test_bad_input_and_access(self):
        for n in (-1, 1.2, True, "1", None, 2**53):
            self.assertEqual(self.edit({self.sku: n}).status_code, 422)
        self.assertEqual(self.edit({"invalid": 1}).status_code, 422)
        self.assertEqual(
            self.edit(dict.fromkeys(self.plan["order"]["quantities"], 0)).status_code,
            422,
        )
        self.assertEqual(Order.objects.get().version, 1)
        branch = Branch.objects.create(name="Waiting", code="waiting")
        BranchManager.objects.create(branch_id=branch.code, user=self.manager)
        waiting = self.client.get("/api/v1/branches/waiting/plan")
        self.assertEqual(
            (waiting.status_code, waiting.json()["code"]), (409, "plan_not_ready")
        )
        BranchManager.objects.filter(branch_id="demo").delete()
        self.assertEqual(self.client.get(PLAN).status_code, 403)
        self.assertEqual(self.edit({self.sku: 8}).status_code, 403)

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
