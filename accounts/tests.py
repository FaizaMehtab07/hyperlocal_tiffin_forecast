from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from .models import User


class UserModelTests(TestCase):
    def test_valid_cook_user(self):
        user = User(
            username="asha_cook",
            role=User.Role.COOK,
            phone="9876543210",
            pincode="560001",
        )
        user.set_password("StrongPass123!")
        user.full_clean()
        self.assertTrue(user.is_cook)
        self.assertFalse(user.is_customer)

    def test_invalid_pincode_rejected(self):
        user = User(
            username="bad_pin",
            role=User.Role.CUSTOMER,
            phone="9876543210",
            pincode="5600A",
        )
        user.set_password("StrongPass123!")
        with self.assertRaises(ValidationError):
            user.full_clean()


class AccountAuthFlowTests(TestCase):
    def setUp(self):
        self.cook = User.objects.create_user(
            username="cook1",
            password="Password123!",
            role=User.Role.COOK,
            phone="9876543210",
            pincode="560001",
        )
        self.customer = User.objects.create_user(
            username="cust1",
            password="Password123!",
            role=User.Role.CUSTOMER,
            phone="9876543211",
            pincode="560001",
        )
        self.admin_user = User.objects.create_superuser(
            username="admin1",
            email="admin@example.com",
            password="Password123!",
        )

    def test_register_cook_logs_in_and_redirects_to_cook_page(self):
        response = self.client.post(
            reverse("accounts:register"),
            {
                "username": "new_cook",
                "role": User.Role.COOK,
                "phone": "9988776655",
                "pincode": "400001",
                "password1": "SafePass123!",
                "password2": "SafePass123!",
            },
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "tiffin/cook_dashboard.html")
        created = User.objects.get(username="new_cook")
        self.assertEqual(created.role, User.Role.COOK)
        self.assertEqual(created.pincode, "400001")
        self.assertFalse(created.is_staff)

    def test_register_rejects_invalid_pincode(self):
        response = self.client.post(
            reverse("accounts:register"),
            {
                "username": "bad_cust",
                "role": User.Role.CUSTOMER,
                "phone": "9988776655",
                "pincode": "12345",
                "password1": "SafePass123!",
                "password2": "SafePass123!",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="bad_cust").exists())
        self.assertContains(response, "Enter a valid 6-digit pincode.")

    def test_login_routes_each_role_to_its_own_page(self):
        resp_cook = self.client.post(
            reverse("accounts:login"),
            {"username": "cook1", "password": "Password123!"},
            follow=True,
        )
        self.assertRedirects(resp_cook, reverse("tiffin:cook_dashboard"))
        self.assertContains(resp_cook, "Cook Dashboard")

        self.client.post(reverse("accounts:logout"))

        resp_cust = self.client.post(
            reverse("accounts:login"),
            {"username": "cust1", "password": "Password123!"},
            follow=True,
        )
        self.assertRedirects(resp_cust, reverse("tiffin:customer_menus"))
        self.assertContains(resp_cust, "Open Menus in 560001")

        self.client.post(reverse("accounts:logout"))

        resp_admin = self.client.post(
            reverse("accounts:login"),
            {"username": "admin1", "password": "Password123!"},
        )
        self.assertRedirects(resp_admin, reverse("accounts:home"), fetch_redirect_response=False)
        home_resp = self.client.get(reverse("accounts:home"))
        self.assertRedirects(home_resp, reverse("admin:index"), fetch_redirect_response=False)

    def test_role_isolation_blocks_other_role_and_anonymous_users(self):
        # Anonymous users get redirected to login
        anon_cook = self.client.get(reverse("tiffin:cook_dashboard"))
        self.assertEqual(anon_cook.status_code, 302)
        self.assertIn(reverse("accounts:login"), anon_cook.url)

        anon_cust = self.client.get(reverse("tiffin:customer_menus"))
        self.assertEqual(anon_cust.status_code, 302)
        self.assertIn(reverse("accounts:login"), anon_cust.url)

        # Cook cannot visit customer page
        self.client.force_login(self.cook)
        self.assertEqual(self.client.get(reverse("tiffin:customer_menus")).status_code, 403)
        self.assertEqual(self.client.get(reverse("tiffin:cook_dashboard")).status_code, 200)

        # Customer cannot visit cook page
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(reverse("tiffin:cook_dashboard")).status_code, 403)
        self.assertEqual(self.client.get(reverse("tiffin:customer_menus")).status_code, 200)

    def test_logout_requires_post_and_clears_session(self):
        self.client.force_login(self.customer)
        get_logout = self.client.get(reverse("accounts:logout"))
        self.assertEqual(get_logout.status_code, 405)

        post_logout = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(post_logout, reverse("accounts:login"))
        self.assertEqual(self.client.get(reverse("tiffin:customer_menus")).status_code, 302)

    def test_admin_user_changelist_shows_custom_fields(self):
        self.client.force_login(self.admin_user)
        resp = self.client.get(reverse("admin:accounts_user_changelist"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "560001")
