from io import StringIO
from secrets import token_urlsafe
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client, TestCase

from backend.access import ADMINISTRATOR, MANAGER, account_role
from backend.catalog.models import Branch
from backend.storage.models import BranchManager

ADMIN = "/api/v1/admin"
SESSION = "/api/v1/session"


class AdministrationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin_password = token_urlsafe(24)
        with patch(
            "backend.storage.management.password.getpass",
            side_effect=(cls.admin_password, cls.admin_password),
        ):
            call_command("create_administrator", "operator", stdout=StringIO())
        cls.administrator = get_user_model().objects.get(username="operator")
        Branch.objects.create(code="center", name="Center")
        Branch.objects.create(code="west", name="West")
        Branch.objects.create(code="closed", name="Closed", is_active=False)

    def setUp(self):
        self.admin = Client(enforce_csrf_checks=True)
        self.client = Client(enforce_csrf_checks=True)
        self.password = token_urlsafe(24)

    def write(self, client, method, url, data):
        return getattr(client, method)(
            url,
            data,
            content_type="application/json",
            headers={"X-CSRFToken": client.cookies["csrftoken"].value},
        )

    def sign_in(self, client, username, password):
        client.get(SESSION)
        response = self.write(
            client,
            "post",
            SESSION + "/login",
            {"username": username, "password": password},
        )
        self.assertEqual(response.status_code, 200)
        return response.json()

    def sign_in_admin(self):
        return self.sign_in(self.admin, "operator", self.admin_password)

    def request_account(self, client, **fields):
        payload = {
            "username": "manager-pilot",
            "password": self.password,
            "branch_ids": ["center"],
        }
        return self.write(client, "post", ADMIN + "/managers", payload | fields)

    def issue_manager(self):
        response = self.request_account(self.admin)
        self.assertEqual(response.status_code, 201)
        return response.json()

    def test_administrator_issues_manager_account_and_reassigns_open_session(self):
        self.assertFalse(self.administrator.is_superuser)
        session = self.sign_in_admin()
        self.assertEqual(session["username"], "operator")
        self.assertEqual(session["role"], ADMINISTRATOR)
        self.assertEqual(
            [branch["branch_id"] for branch in session["branches"]], ["center", "west"]
        )
        self.assertEqual(
            [branch["branch_id"] for branch in session["analytics_branches"]],
            ["center", "west"],
        )
        self.assertEqual(
            [
                branch["branch_id"]
                for branch in self.admin.get(ADMIN + "/branches").json()
            ],
            ["center", "west"],
        )
        issued = self.issue_manager()
        self.assertEqual(issued["branch_ids"], ["center"])
        self.assertNotIn("password", issued)
        self.assertEqual(self.admin.get(ADMIN + "/managers").json(), [issued])
        self.assertEqual(
            self.sign_in(self.client, "manager-pilot", self.password)["role"], MANAGER
        )
        self.assertEqual(
            self.admin.get("/api/v1/branches/center/plan").status_code, 409
        )
        self.assertEqual(
            self.admin.get("/api/v1/branches/west/orders").status_code, 200
        )
        self.assertEqual(
            self.admin.get("/api/v1/branches/closed/orders").status_code, 403
        )
        self.assertEqual(
            self.client.get("/api/v1/branches/center/plan").status_code, 409
        )
        self.assertEqual(self.client.get("/api/v1/branches/west/plan").status_code, 403)

        url = f"{ADMIN}/managers/{issued['manager_id']}/branches"
        for _ in range(2):
            response = self.write(
                self.admin, "put", url, {"branch_ids": ["west", "west"]}
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["branch_ids"], ["west"])
        self.assertEqual(
            self.client.get("/api/v1/branches/center/plan").status_code, 403
        )
        self.assertEqual(self.client.get("/api/v1/branches/west/plan").status_code, 409)

        response = self.write(self.admin, "put", url, {"branch_ids": []})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/api/v1/branches/west/plan").status_code, 403)
        self.assertEqual(self.client.get(SESSION).json()["role"], MANAGER)
        self.assertEqual(self.client.get(SESSION).json()["branches"], [])
        self.assertEqual(self.client.get(SESSION).json()["analytics_branches"], [])

    def test_admin_routes_require_role_and_csrf(self):
        self.client.get(SESSION)
        self.assertEqual(self.client.get(ADMIN + "/managers").status_code, 401)
        self.assertEqual(self.request_account(self.client).status_code, 401)
        self.sign_in_admin()
        self.assertEqual(self.admin.post(ADMIN + "/managers", {}).status_code, 403)
        issued = self.issue_manager()
        self.sign_in(self.client, "manager-pilot", self.password)
        self.assertEqual(self.client.get(ADMIN + "/branches").status_code, 403)
        self.assertEqual(self.request_account(self.client).status_code, 403)
        url = f"{ADMIN}/managers/{issued['manager_id']}/branches"
        self.assertEqual(
            self.write(self.client, "put", url, {"branch_ids": ["west"]}).status_code,
            403,
        )
        self.assertEqual(
            self.admin.put(
                url, {"branch_ids": ["west"]}, content_type="application/json"
            ).status_code,
            403,
        )
        self.administrator.groups.clear()
        self.assertEqual(self.admin.get(ADMIN + "/managers").status_code, 403)

    def test_invalid_assignments_and_extra_roles_leave_accounts_unchanged(self):
        self.sign_in_admin()
        for fields in (
            {"branch_ids": ["center", "closed"]},
            {"branch_ids": []},
            {"role": ADMINISTRATOR},
        ):
            with self.subTest(fields=fields):
                self.assertEqual(
                    self.request_account(self.admin, **fields).status_code, 422
                )
        self.assertEqual(self.admin.get(ADMIN + "/managers").json(), [])

        issued = self.issue_manager()
        self.assertEqual(
            self.request_account(self.admin, branch_ids=["west"]).status_code, 409
        )
        url = f"{ADMIN}/managers/{issued['manager_id']}/branches"
        self.assertEqual(
            self.write(
                self.admin, "put", url, {"branch_ids": ["west", "missing"]}
            ).status_code,
            422,
        )
        self.assertEqual(self.admin.get(ADMIN + "/managers").json(), [issued])
        url = f"{ADMIN}/managers/{self.administrator.pk}/branches"
        self.assertEqual(
            self.write(self.admin, "put", url, {"branch_ids": ["west"]}).status_code,
            404,
        )

    def test_branch_assignment_and_django_staff_alone_do_not_grant_roles(self):
        user = get_user_model().objects.create_user(username="staff", is_staff=True)
        BranchManager.objects.create(user=user, branch_id="center")
        self.client.force_login(user)
        self.assertIsNone(account_role(user))
        self.assertEqual(self.client.get(SESSION).json()["branches"], [])
        self.assertEqual(
            self.client.get("/api/v1/branches/center/plan").status_code, 403
        )
        self.assertEqual(self.client.get(ADMIN + "/managers").status_code, 403)
