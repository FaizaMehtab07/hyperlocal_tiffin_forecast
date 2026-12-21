from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User

from .models import DailyMenu


class DailyMenuModelTests(TestCase):
    def setUp(self):
        self.cook1 = User.objects.create_user(
            username="cook1",
            password="Password123!",
            role=User.Role.COOK,
            phone="9876543210",
            pincode="560001",
        )
        self.cook2 = User.objects.create_user(
            username="cook2",
            password="Password123!",
            role=User.Role.COOK,
            phone="9876543211",
            pincode="560001",
        )
        self.today = timezone.localdate()
        self.future_cutoff = timezone.now() + timedelta(hours=3)

    def test_boxes_left_initialized_to_box_limit(self):
        menu = DailyMenu.objects.create(
            cook=self.cook1,
            date=self.today,
            dish_name="Rajma Chawal",
            price=Decimal("120.00"),
            cutoff_at=self.future_cutoff,
            box_limit=15,
        )
        self.assertEqual(menu.boxes_left, 15)

    def test_price_and_box_limit_must_be_positive(self):
        bad_price = DailyMenu(
            cook=self.cook1,
            date=self.today,
            dish_name="Poha",
            price=Decimal("0.00"),
            cutoff_at=self.future_cutoff,
            box_limit=10,
        )
        with self.assertRaises(ValidationError):
            bad_price.full_clean()

        bad_limit = DailyMenu(
            cook=self.cook1,
            date=self.today,
            dish_name="Poha",
            price=Decimal("60.00"),
            cutoff_at=self.future_cutoff,
            box_limit=0,
        )
        with self.assertRaises(ValidationError):
            bad_limit.full_clean()

    def test_one_menu_per_cook_per_date_enforced(self):
        DailyMenu.objects.create(
            cook=self.cook1,
            date=self.today,
            dish_name="Idli Sambar",
            price=Decimal("80.00"),
            cutoff_at=self.future_cutoff,
            box_limit=10,
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                DailyMenu.objects.create(
                    cook=self.cook1,
                    date=self.today,
                    dish_name="Dosa",
                    price=Decimal("90.00"),
                    cutoff_at=self.future_cutoff,
                    box_limit=10,
                )

        # Different cook on the same date is allowed
        other = DailyMenu.objects.create(
            cook=self.cook2,
            date=self.today,
            dish_name="Dosa",
            price=Decimal("90.00"),
            cutoff_at=self.future_cutoff,
            box_limit=10,
        )
        self.assertEqual(other.cook, self.cook2)


class CookMenuViewTests(TestCase):
    def setUp(self):
        self.cook1 = User.objects.create_user(
            username="cook1",
            password="Password123!",
            role=User.Role.COOK,
            phone="9876543210",
            pincode="560001",
        )
        self.cook2 = User.objects.create_user(
            username="cook2",
            password="Password123!",
            role=User.Role.COOK,
            phone="9876543211",
            pincode="560001",
        )
        self.customer = User.objects.create_user(
            username="cust1",
            password="Password123!",
            role=User.Role.CUSTOMER,
            phone="9876543212",
            pincode="560001",
        )
        self.today = timezone.localdate()
        self.future_cutoff = timezone.now() + timedelta(hours=4)
        self.cutoff_str = timezone.localtime(self.future_cutoff).strftime("%Y-%m-%dT%H:%M")

    def test_cook_creates_menu_and_sees_it_on_dashboard(self):
        self.client.force_login(self.cook1)
        resp = self.client.post(
            reverse("tiffin:menu_create"),
            {
                "date": self.today.isoformat(),
                "dish_name": "Paneer Butter Masala",
                "price": "150.00",
                "cutoff_at": self.cutoff_str,
                "box_limit": 20,
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Paneer Butter Masala")
        menu = DailyMenu.objects.get(cook=self.cook1, date=self.today)
        self.assertEqual(menu.boxes_left, 20)

    def test_duplicate_menu_same_date_shows_form_error(self):
        DailyMenu.objects.create(
            cook=self.cook1,
            date=self.today,
            dish_name="Khichdi",
            price=Decimal("100.00"),
            cutoff_at=self.future_cutoff,
            box_limit=10,
        )
        self.client.force_login(self.cook1)
        resp = self.client.post(
            reverse("tiffin:menu_create"),
            {
                "date": self.today.isoformat(),
                "dish_name": "Pulao",
                "price": "110.00",
                "cutoff_at": self.cutoff_str,
                "box_limit": 10,
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "already have a menu published for this date")
        self.assertEqual(DailyMenu.objects.filter(cook=self.cook1).count(), 1)

    def test_edit_adjusts_boxes_left_safely_without_overwriting(self):
        menu = DailyMenu.objects.create(
            cook=self.cook1,
            date=self.today,
            dish_name="Dal Tadka Thali",
            price=Decimal("120.00"),
            cutoff_at=self.future_cutoff,
            box_limit=10,
            boxes_left=7,  # 3 boxes already sold
        )
        self.client.force_login(self.cook1)
        resp = self.client.post(
            reverse("tiffin:menu_edit", args=[menu.pk]),
            {
                "date": self.today.isoformat(),
                "dish_name": "Dal Tadka Thali",
                "price": "130.00",
                "cutoff_at": self.cutoff_str,
                "box_limit": 15,
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        menu.refresh_from_db()
        self.assertEqual(menu.box_limit, 15)
        self.assertEqual(menu.boxes_left, 12)  # 7 + (15 - 10)
        self.assertEqual(menu.price, Decimal("130.00"))

    def test_edit_rejects_box_limit_below_sold_count(self):
        menu = DailyMenu.objects.create(
            cook=self.cook1,
            date=self.today,
            dish_name="Aloo Paratha",
            price=Decimal("90.00"),
            cutoff_at=self.future_cutoff,
            box_limit=10,
            boxes_left=4,  # 6 boxes already sold
        )
        self.client.force_login(self.cook1)
        resp = self.client.post(
            reverse("tiffin:menu_edit", args=[menu.pk]),
            {
                "date": self.today.isoformat(),
                "dish_name": "Aloo Paratha",
                "price": "90.00",
                "cutoff_at": self.cutoff_str,
                "box_limit": 5,
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "cannot be less than 6")
        menu.refresh_from_db()
        self.assertEqual(menu.box_limit, 10)
        self.assertEqual(menu.boxes_left, 4)

    def test_cook_cannot_edit_another_cooks_menu(self):
        menu = DailyMenu.objects.create(
            cook=self.cook1,
            date=self.today,
            dish_name="Secret Recipe",
            price=Decimal("100.00"),
            cutoff_at=self.future_cutoff,
            box_limit=10,
        )
        self.client.force_login(self.cook2)
        self.assertEqual(
            self.client.get(reverse("tiffin:menu_edit", args=[menu.pk])).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse("tiffin:menu_edit", args=[menu.pk]),
                {
                    "date": self.today.isoformat(),
                    "dish_name": "Hacked",
                    "price": "1.00",
                    "cutoff_at": self.cutoff_str,
                    "box_limit": 1,
                },
            ).status_code,
            403,
        )
        menu.refresh_from_db()
        self.assertEqual(menu.dish_name, "Secret Recipe")

    def test_customer_cannot_access_cook_menu_pages(self):
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(reverse("tiffin:cook_dashboard")).status_code, 403)
        self.assertEqual(self.client.get(reverse("tiffin:menu_create")).status_code, 403)


class CustomerMenuListTests(TestCase):
    def setUp(self):
        self.cook_same_pin = User.objects.create_user(
            username="cook_560001",
            password="Password123!",
            role=User.Role.COOK,
            phone="9876543210",
            pincode="560001",
        )
        self.cook_same_pin_2 = User.objects.create_user(
            username="cook_560001_b",
            password="Password123!",
            role=User.Role.COOK,
            phone="9876543213",
            pincode="560001",
        )
        self.cook_other_pin = User.objects.create_user(
            username="cook_400001",
            password="Password123!",
            role=User.Role.COOK,
            phone="9876543211",
            pincode="400001",
        )
        self.customer = User.objects.create_user(
            username="cust_560001",
            password="Password123!",
            role=User.Role.CUSTOMER,
            phone="9876543212",
            pincode="560001",
        )
        self.today = timezone.localdate()
        self.tomorrow = self.today + timedelta(days=1)

    def test_customer_sees_only_open_menus_in_their_pincode(self):
        # 1. Open menu in same pincode -> SHOULD appear
        DailyMenu.objects.create(
            cook=self.cook_same_pin,
            date=self.today,
            dish_name="Local Veg Thali",
            price=Decimal("110.00"),
            cutoff_at=timezone.now() + timedelta(hours=2),
            box_limit=10,
            boxes_left=5,
        )
        # 2. Sold-out menu in same pincode -> should NOT appear
        DailyMenu.objects.create(
            cook=self.cook_same_pin,
            date=self.tomorrow,
            dish_name="Sold Out Biryani",
            price=Decimal("180.00"),
            cutoff_at=timezone.now() + timedelta(days=1),
            box_limit=10,
            boxes_left=0,
        )
        # 3. Past cut-off menu in same pincode -> should NOT appear
        DailyMenu.objects.create(
            cook=self.cook_same_pin_2,
            date=self.today,
            dish_name="Closed Past Cutoff",
            price=Decimal("95.00"),
            cutoff_at=timezone.now() - timedelta(minutes=5),
            box_limit=10,
            boxes_left=8,
        )
        # 4. Open menu in different pincode -> should NOT appear
        DailyMenu.objects.create(
            cook=self.cook_other_pin,
            date=self.today,
            dish_name="Other Pincode Pav Bhaji",
            price=Decimal("130.00"),
            cutoff_at=timezone.now() + timedelta(hours=2),
            box_limit=10,
            boxes_left=8,
        )

        self.client.force_login(self.customer)
        resp = self.client.get(reverse("tiffin:customer_menus"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Local Veg Thali")
        self.assertNotContains(resp, "Sold Out Biryani")
        self.assertNotContains(resp, "Closed Past Cutoff")
        self.assertNotContains(resp, "Other Pincode Pav Bhaji")

    def test_cook_cannot_access_customer_menus(self):
        self.client.force_login(self.cook_same_pin)
        self.assertEqual(self.client.get(reverse("tiffin:customer_menus")).status_code, 403)
