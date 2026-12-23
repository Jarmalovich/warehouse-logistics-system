import json
import os
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse
from rest_framework.test import APITestCase

from catalog.models import Counterparty, Product, Unit
from stock.models import StockDocument
from warehouse.models import StorageCell, StorageZone, Warehouse

from .roles import (
    ROLE_ADMIN,
    ROLE_GROUPS,
    ROLE_MANAGER,
    ROLE_STOREKEEPER,
    assign_role,
    get_user_permissions,
    get_user_role_code,
    user_payload,
)


class RoleHelpersTests(TestCase):
    def setUp(self):
        self.user_model = get_user_model()
        self.user = self.user_model.objects.create_user(
            username="worker",
            password="test-password-123",
        )

    def test_predefined_role_groups_exist(self):
        self.assertEqual(
            set(Group.objects.filter(name__in=ROLE_GROUPS.values()).values_list("name", flat=True)),
            set(ROLE_GROUPS.values()),
        )

    def test_user_without_group_has_no_role(self):
        self.assertIsNone(get_user_role_code(self.user))
        payload = user_payload(self.user)
        self.assertIsNone(payload["role"])
        self.assertEqual(
            payload["permissions"],
            {"manage_documents": False, "manage_references": False, "open_admin": False},
        )

    def test_role_groups_map_to_permissions(self):
        assign_role(self.user, ROLE_MANAGER)
        self.assertEqual(get_user_role_code(self.user), ROLE_MANAGER)
        self.assertEqual(
            get_user_permissions(self.user),
            {"manage_documents": False, "manage_references": False, "open_admin": False},
        )

        assign_role(self.user, ROLE_STOREKEEPER)
        self.assertEqual(get_user_role_code(self.user), ROLE_STOREKEEPER)
        self.assertTrue(get_user_permissions(self.user)["manage_documents"])
        self.assertFalse(get_user_permissions(self.user)["manage_references"])

        assign_role(self.user, ROLE_ADMIN)
        self.assertEqual(get_user_role_code(self.user), ROLE_ADMIN)
        self.assertTrue(get_user_permissions(self.user)["manage_references"])

    def test_superuser_is_administrator_even_without_group(self):
        admin = self.user_model.objects.create_superuser(
            username="root",
            email="root@example.com",
            password="test-password-123",
        )
        self.assertEqual(get_user_role_code(admin), ROLE_ADMIN)
        self.assertTrue(get_user_permissions(admin)["open_admin"])


class AuthenticationFlowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        user_model = get_user_model()
        cls.storekeeper = user_model.objects.create_user(
            username="storekeeper_flow",
            password="Storekeeper-Pass-123",
        )
        assign_role(cls.storekeeper, ROLE_STOREKEEPER)
        cls.manager = user_model.objects.create_user(
            username="manager_flow",
            password="Manager-Pass-123",
        )
        assign_role(cls.manager, ROLE_MANAGER)
        cls.no_role = user_model.objects.create_user(
            username="no_role_flow",
            password="NoRole-Pass-123",
        )

    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)

    def _csrf(self):
        return self.client.cookies["csrftoken"].value

    def _login(self, username, password):
        return self.client.post(
            "/api/v1/auth/login/",
            data=json.dumps({"username": username, "password": password}),
            content_type="application/json",
            HTTP_X_CSRFTOKEN=self._csrf(),
        )

    def test_me_sets_csrf_cookie_and_reports_anonymous(self):
        response = self.client.get("/api/v1/auth/me/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"authenticated": False})
        self.assertIn("csrftoken", response.cookies)

    def test_login_requires_csrf(self):
        self.client.get("/api/v1/auth/me/")
        response = self.client.post(
            "/api/v1/auth/login/",
            data=json.dumps({"username": "storekeeper_flow", "password": "Storekeeper-Pass-123"}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 403)

    def test_login_me_logout_flow(self):
        self.client.get("/api/v1/auth/me/")
        response = self._login("storekeeper_flow", "Storekeeper-Pass-123")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {
                "username": response.json()["username"],
                "role": response.json()["role"],
                "role_display": response.json()["role_display"],
            },
            {
                "username": "storekeeper_flow",
                "role": ROLE_STOREKEEPER,
                "role_display": "Кладовщик",
            },
        )
        self.assertTrue(response.json()["permissions"]["manage_documents"])
        self.assertFalse(response.json()["permissions"]["manage_references"])

        me_response = self.client.get("/api/v1/auth/me/")
        self.assertTrue(me_response.json()["authenticated"])
        self.assertEqual(me_response.json()["role"], ROLE_STOREKEEPER)
        self.assertEqual(self.client.get("/api/v1/products/").status_code, 200)

        logout_response = self.client.post(
            "/api/v1/auth/logout/",
            data="{}",
            content_type="application/json",
            HTTP_X_CSRFTOKEN=self._csrf(),
        )
        self.assertEqual(logout_response.status_code, 200)
        self.assertEqual(logout_response.json(), {"authenticated": False})
        self.assertFalse(self.client.get("/api/v1/auth/me/").json()["authenticated"])
        self.assertEqual(self.client.get("/api/v1/products/").status_code, 403)

    def test_wrong_password_and_unknown_user_are_rejected(self):
        self.client.get("/api/v1/auth/me/")
        self.assertEqual(self._login("storekeeper_flow", "wrong").status_code, 401)
        self.assertEqual(self._login("missing_user", "wrong").status_code, 401)
        self.assertFalse(self.client.get("/api/v1/auth/me/").json()["authenticated"])

    def test_user_without_role_cannot_login(self):
        self.client.get("/api/v1/auth/me/")
        response = self._login("no_role_flow", "NoRole-Pass-123")

        self.assertEqual(response.status_code, 403)
        self.assertIn("роль", response.json()["detail"])
        self.assertFalse(self.client.get("/api/v1/auth/me/").json()["authenticated"])

    def test_api_is_closed_for_anonymous_but_health_is_public(self):
        self.assertEqual(self.client.get("/api/v1/products/").status_code, 403)
        self.assertEqual(self.client.get("/api/v1/documents/").status_code, 403)
        self.assertEqual(self.client.get("/health/").status_code, 200)
        self.assertEqual(self.client.get("/").status_code, 200)


class RolePermissionsAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        user_model = get_user_model()
        cls.admin = user_model.objects.create_superuser(
            username="roles_admin",
            email="roles_admin@example.com",
            password="Admin-Pass-123",
        )
        cls.storekeeper = user_model.objects.create_user(
            username="roles_storekeeper", password="Storekeeper-Pass-123"
        )
        assign_role(cls.storekeeper, ROLE_STOREKEEPER)
        cls.manager = user_model.objects.create_user(
            username="roles_manager", password="Manager-Pass-123"
        )
        assign_role(cls.manager, ROLE_MANAGER)
        cls.no_role = user_model.objects.create_user(
            username="roles_no_role", password="NoRole-Pass-123"
        )

        cls.unit = Unit.objects.create(code="шт", name="Штука")
        cls.product = Product.objects.create(
            name="Тестовый товар", sku="ROLE-001", unit=cls.unit
        )
        cls.counterparty = Counterparty.objects.create(
            code="ROLE-SUP", name="Поставщик", kind=Counterparty.Kind.SUPPLIER
        )
        cls.warehouse = Warehouse.objects.create(code="WH-ROLE", name="Склад ролей")
        cls.zone = StorageZone.objects.create(
            warehouse=cls.warehouse, code="A", name="Зона A"
        )
        cls.cell = StorageCell.objects.create(zone=cls.zone, code="A-01-01")

    def setUp(self):
        self.client.force_authenticate(self.storekeeper)

    def receipt_payload(self):
        return {
            "doc_type": "receipt",
            "warehouse": self.warehouse.pk,
            "counterparty": self.counterparty.pk,
            "lines": [
                {
                    "product": self.product.pk,
                    "quantity": "5",
                    "to_cell": self.cell.pk,
                }
            ],
        }

    def test_anonymous_has_no_api_access(self):
        self.client.force_authenticate(user=None)
        for url in (
            "/api/v1/products/",
            "/api/v1/balances/",
            "/api/v1/documents/",
            "/api/v1/movements/",
        ):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post("/api/v1/documents/", {}, format="json").status_code, 403)

    def test_authenticated_user_without_role_has_no_api_access(self):
        self.client.force_authenticate(self.no_role)
        self.assertEqual(self.client.get("/api/v1/products/").status_code, 403)
        self.assertEqual(self.client.post("/api/v1/documents/", {}, format="json").status_code, 403)

    def test_manager_can_read_everything(self):
        self.client.force_authenticate(self.manager)
        for url in (
            "/api/v1/units/",
            "/api/v1/products/",
            "/api/v1/counterparties/",
            "/api/v1/warehouses/",
            "/api/v1/documents/",
            "/api/v1/balances/",
            "/api/v1/movements/",
        ):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_manager_cannot_create_or_change_documents(self):
        draft = self.client.post("/api/v1/documents/", self.receipt_payload(), format="json")
        self.assertEqual(draft.status_code, 201)
        document_id = draft.json()["id"]

        self.client.force_authenticate(self.manager)
        self.assertEqual(
            self.client.post("/api/v1/documents/", self.receipt_payload(), format="json").status_code,
            403,
        )
        self.assertEqual(
            self.client.post(f"/api/v1/documents/{document_id}/post/", {}, format="json").status_code,
            403,
        )
        self.assertEqual(
            self.client.delete(f"/api/v1/documents/{document_id}/").status_code, 403
        )
        self.assertTrue(StockDocument.objects.filter(pk=document_id).exists())

    def test_manager_cannot_use_admin_or_change_reference_data(self):
        admin_client = Client()
        admin_client.force_login(self.manager)
        self.assertEqual(
            admin_client.get(reverse("admin:catalog_product_add")).status_code, 302
        )
        self.client.force_authenticate(self.manager)
        self.assertEqual(
            self.client.post(
                "/api/v1/products/",
                {"name": "Новый", "sku": "NEW-ROLE", "unit": self.unit.pk},
                format="json",
            ).status_code,
            405,
        )
        self.assertFalse(Product.objects.filter(sku="NEW-ROLE").exists())

    def test_storekeeper_can_create_post_unpost_and_delete_draft(self):
        create_response = self.client.post(
            "/api/v1/documents/", self.receipt_payload(), format="json"
        )
        self.assertEqual(create_response.status_code, 201)
        document_id = create_response.json()["id"]
        post_response = self.client.post(
            f"/api/v1/documents/{document_id}/post/", {}, format="json"
        )
        self.assertEqual(post_response.status_code, 200)
        self.assertEqual(post_response.json()["status"], "posted")
        unpost_response = self.client.post(
            f"/api/v1/documents/{document_id}/unpost/", {}, format="json"
        )
        self.assertEqual(unpost_response.status_code, 200)
        self.assertEqual(unpost_response.json()["status"], "draft")
        delete_response = self.client.delete(f"/api/v1/documents/{document_id}/")
        self.assertEqual(delete_response.status_code, 204)
        self.assertFalse(StockDocument.objects.filter(pk=document_id).exists())

    def test_storekeeper_can_read_balances_and_movements(self):
        for url in ("/api/v1/balances/", "/api/v1/movements/", "/api/v1/products/"):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_storekeeper_cannot_use_admin(self):
        admin_client = Client()
        admin_client.force_login(self.storekeeper)
        self.assertEqual(
            admin_client.get(reverse("admin:catalog_product_add")).status_code, 302
        )

    def test_administrator_can_manage_documents(self):
        self.client.force_authenticate(self.admin)
        create_response = self.client.post(
            "/api/v1/documents/", self.receipt_payload(), format="json"
        )
        self.assertEqual(create_response.status_code, 201)
        document_id = create_response.json()["id"]
        self.assertEqual(
            self.client.post(
                f"/api/v1/documents/{document_id}/post/", {}, format="json"
            ).status_code,
            200,
        )

    def test_administrator_can_open_admin_for_directories(self):
        admin_client = Client()
        admin_client.force_login(self.admin)
        self.assertEqual(
            admin_client.get(reverse("admin:catalog_product_add")).status_code, 200
        )
        response = admin_client.get("/api/v1/auth/me/")
        self.assertEqual(response.json()["role"], ROLE_ADMIN)
        self.assertTrue(response.json()["permissions"]["manage_references"])


class SeedRoleUsersCommandTests(TestCase):
    @patch.dict(
        os.environ,
        {
            "WEARTRACK_STOREKEEPER_PASSWORD": "Storekeeper-Seed-123",
            "WEARTRACK_MANAGER_PASSWORD": "Manager-Seed-123",
        },
    )
    def test_seed_role_users_is_idempotent(self):
        out = StringIO()
        call_command("seed_role_users", stdout=out)
        call_command("seed_role_users", stdout=out)

        user_model = get_user_model()
        storekeeper = user_model.objects.get(username="storekeeper")
        manager = user_model.objects.get(username="manager")
        self.assertTrue(storekeeper.check_password("Storekeeper-Seed-123"))
        self.assertTrue(manager.check_password("Manager-Seed-123"))
        self.assertEqual(get_user_role_code(storekeeper), ROLE_STOREKEEPER)
        self.assertEqual(get_user_role_code(manager), ROLE_MANAGER)
        self.assertEqual(user_model.objects.filter(username="storekeeper").count(), 1)
        self.assertEqual(user_model.objects.filter(username="manager").count(), 1)

    def test_seed_role_users_skips_missing_passwords(self):
        with patch.dict(os.environ, {}, clear=True):
            out = StringIO()
            call_command("seed_role_users", stdout=out)
        self.assertIn("не задан", out.getvalue())
        self.assertFalse(get_user_model().objects.filter(username="manager").exists())
