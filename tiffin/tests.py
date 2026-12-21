from datetime import timedelta
from decimal import Decimal
from io import StringIO

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.db.models.functions import Coalesce
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User

from .models import DailyMenu, Holiday, Order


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


class OrderModelTests(TestCase):
    def test_quantity_must_be_at_least_one(self):
        cook = User.objects.create_user(
            username="cook_q",
            password="Password123!",
            role=User.Role.COOK,
            phone="9876543210",
            pincode="560001",
        )
        cust = User.objects.create_user(
            username="cust_q",
            password="Password123!",
            role=User.Role.CUSTOMER,
            phone="9876543211",
            pincode="560001",
        )
        menu = DailyMenu.objects.create(
            cook=cook,
            date=timezone.localdate(),
            dish_name="Poha",
            price=Decimal("70.00"),
            cutoff_at=timezone.now() + timedelta(hours=2),
            box_limit=5,
        )
        order = Order(menu=menu, customer=cust, quantity=0)
        with self.assertRaises(ValidationError):
            order.full_clean()


class OrderingAndCancellingTests(TestCase):
    def setUp(self):
        self.cook = User.objects.create_user(
            username="cook_ord",
            password="Password123!",
            role=User.Role.COOK,
            phone="9876543210",
            pincode="560001",
        )
        self.cust1 = User.objects.create_user(
            username="cust1_ord",
            password="Password123!",
            role=User.Role.CUSTOMER,
            phone="9876543211",
            pincode="560001",
        )
        self.cust2 = User.objects.create_user(
            username="cust2_ord",
            password="Password123!",
            role=User.Role.CUSTOMER,
            phone="9876543212",
            pincode="560001",
        )
        self.cust_other_pin = User.objects.create_user(
            username="cust_other",
            password="Password123!",
            role=User.Role.CUSTOMER,
            phone="9876543213",
            pincode="400001",
        )
        self.today = timezone.localdate()
        self.future_cutoff = timezone.now() + timedelta(hours=3)
        self.menu = DailyMenu.objects.create(
            cook=self.cook,
            date=self.today,
            dish_name="Chole Bhature",
            price=Decimal("120.00"),
            cutoff_at=self.future_cutoff,
            box_limit=5,
        )

    def test_customer_places_order_and_decrements_boxes_left(self):
        self.client.force_login(self.cust1)
        resp = self.client.post(
            reverse("tiffin:order_create", args=[self.menu.pk]),
            {"quantity": 2},
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Chole Bhature")
        self.menu.refresh_from_db()
        self.assertEqual(self.menu.boxes_left, 3)
        order = Order.objects.get(customer=self.cust1, menu=self.menu)
        self.assertEqual(order.quantity, 2)
        self.assertEqual(order.status, Order.Status.PLACED)
        self.assertEqual(order.total_price, Decimal("240.00"))

    def test_last_box_not_sold_twice_and_sold_out_rejected(self):
        self.menu.boxes_left = 1
        self.menu.save(update_fields=["boxes_left"])

        # Customer 1 buys the last box
        self.client.force_login(self.cust1)
        resp1 = self.client.post(
            reverse("tiffin:order_create", args=[self.menu.pk]),
            {"quantity": 1},
        )
        self.assertRedirects(resp1, reverse("tiffin:my_orders"))
        self.menu.refresh_from_db()
        self.assertEqual(self.menu.boxes_left, 0)

        # Customer 2 tries to buy from the now sold-out menu
        self.client.force_login(self.cust2)
        resp2 = self.client.post(
            reverse("tiffin:order_create", args=[self.menu.pk]),
            {"quantity": 1},
        )
        self.assertEqual(resp2.status_code, 200)
        self.assertContains(resp2, "sold out")
        self.menu.refresh_from_db()
        self.assertEqual(self.menu.boxes_left, 0)
        self.assertEqual(Order.objects.filter(menu=self.menu).count(), 1)

    def test_order_exceeding_boxes_left_rejected(self):
        self.client.force_login(self.cust1)
        resp = self.client.post(
            reverse("tiffin:order_create", args=[self.menu.pk]),
            {"quantity": 6},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Only 5 box(es) left")
        self.menu.refresh_from_db()
        self.assertEqual(self.menu.boxes_left, 5)
        self.assertEqual(Order.objects.count(), 0)

    def test_cannot_order_after_cutoff_on_server(self):
        self.menu.cutoff_at = timezone.now() - timedelta(minutes=1)
        self.menu.save(update_fields=["cutoff_at"])

        self.client.force_login(self.cust1)
        resp = self.client.post(
            reverse("tiffin:order_create", args=[self.menu.pk]),
            {"quantity": 1},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "cut-off time for this menu has passed")
        self.menu.refresh_from_db()
        self.assertEqual(self.menu.boxes_left, 5)
        self.assertEqual(Order.objects.count(), 0)

    def test_cannot_cancel_after_cutoff_on_server(self):
        self.client.force_login(self.cust1)
        self.client.post(
            reverse("tiffin:order_create", args=[self.menu.pk]),
            {"quantity": 2},
        )
        order = Order.objects.get(customer=self.cust1)

        # Move cut-off into the past
        self.menu.cutoff_at = timezone.now() - timedelta(minutes=1)
        self.menu.save(update_fields=["cutoff_at"])

        resp = self.client.post(
            reverse("tiffin:order_cancel", args=[order.pk]),
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "after the cut-off time")
        order.refresh_from_db()
        self.menu.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PLACED)
        self.assertIsNone(order.cancelled_at)
        self.assertEqual(self.menu.boxes_left, 3)

    def test_double_cancel_does_not_return_boxes_twice(self):
        self.client.force_login(self.cust1)
        self.client.post(
            reverse("tiffin:order_create", args=[self.menu.pk]),
            {"quantity": 2},
        )
        order = Order.objects.get(customer=self.cust1)
        self.menu.refresh_from_db()
        self.assertEqual(self.menu.boxes_left, 3)

        # First cancel succeeds and returns 2 boxes
        resp1 = self.client.post(
            reverse("tiffin:order_cancel", args=[order.pk]),
            follow=True,
        )
        self.assertEqual(resp1.status_code, 200)
        order.refresh_from_db()
        self.menu.refresh_from_db()
        self.assertEqual(order.status, Order.Status.CANCELLED)
        self.assertIsNotNone(order.cancelled_at)
        self.assertEqual(self.menu.boxes_left, 5)

        # Second cancel must NOT add 2 boxes again
        resp2 = self.client.post(
            reverse("tiffin:order_cancel", args=[order.pk]),
            follow=True,
        )
        self.assertEqual(resp2.status_code, 200)
        self.assertContains(resp2, "already cancelled")
        self.menu.refresh_from_db()
        self.assertEqual(self.menu.boxes_left, 5)

    def test_pincode_and_ownership_checks_on_orders(self):
        # Customer from another pincode cannot order
        self.client.force_login(self.cust_other_pin)
        self.assertEqual(
            self.client.post(
                reverse("tiffin:order_create", args=[self.menu.pk]),
                {"quantity": 1},
            ).status_code,
            403,
        )

        # cust1 places an order; cust2 cannot see or cancel cust1's order
        self.client.force_login(self.cust1)
        self.client.post(
            reverse("tiffin:order_create", args=[self.menu.pk]),
            {"quantity": 1},
            follow=True,
        )
        order = Order.objects.get(customer=self.cust1)
        self.client.post(reverse("accounts:logout"))

        self.client.force_login(self.cust2)
        my_orders_resp = self.client.get(reverse("tiffin:my_orders"))
        self.assertNotContains(my_orders_resp, "Chole Bhature")
        cancel_resp = self.client.post(reverse("tiffin:order_cancel", args=[order.pk]))
        self.assertEqual(cancel_resp.status_code, 403)
        order.refresh_from_db()
        self.assertEqual(order.status, Order.Status.PLACED)


class MenuOrderLockTests(TestCase):
    def setUp(self):
        self.cook = User.objects.create_user(
            username="cook_lock",
            password="Password123!",
            role=User.Role.COOK,
            phone="9876543210",
            pincode="560001",
        )
        self.customer = User.objects.create_user(
            username="cust_lock",
            password="Password123!",
            role=User.Role.CUSTOMER,
            phone="9876543211",
            pincode="560001",
        )
        self.today = timezone.localdate()
        self.future_cutoff = timezone.now() + timedelta(hours=3)
        self.cutoff_str = timezone.localtime(self.future_cutoff).strftime("%Y-%m-%dT%H:%M")
        self.menu = DailyMenu.objects.create(
            cook=self.cook,
            date=self.today,
            dish_name="Original Thali",
            price=Decimal("100.00"),
            cutoff_at=self.future_cutoff,
            box_limit=10,
            boxes_left=7,
        )
        self.order = Order.objects.create(
            menu=self.menu,
            customer=self.customer,
            quantity=3,
            status=Order.Status.PLACED,
        )

    def test_date_and_dish_cannot_change_when_active_order_exists(self):
        self.client.force_login(self.cook)
        resp = self.client.post(
            reverse("tiffin:menu_edit", args=[self.menu.pk]),
            {
                "date": (self.today + timedelta(days=1)).isoformat(),
                "dish_name": "Changed Dish",
                "price": "115.00",
                "cutoff_at": self.cutoff_str,
                "box_limit": 12,
            },
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.menu.refresh_from_db()
        # Disabled fields keep original date and dish even when tampered in POST
        self.assertEqual(self.menu.date, self.today)
        self.assertEqual(self.menu.dish_name, "Original Thali")
        self.assertEqual(self.menu.price, Decimal("115.00"))
        self.assertEqual(self.menu.box_limit, 12)
        self.assertEqual(self.menu.boxes_left, 9)  # 7 + (12 - 10)

    def test_box_limit_cannot_go_below_active_sold(self):
        self.client.force_login(self.cook)
        resp = self.client.post(
            reverse("tiffin:menu_edit", args=[self.menu.pk]),
            {
                "price": "100.00",
                "cutoff_at": self.cutoff_str,
                "box_limit": 2,
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "cannot be less than 3")
        self.menu.refresh_from_db()
        self.assertEqual(self.menu.box_limit, 10)
        self.assertEqual(self.menu.boxes_left, 7)

    def test_date_and_dish_remain_locked_even_after_cancel_but_limit_can_drop(self):
        self.order.status = Order.Status.CANCELLED
        self.order.cancelled_at = timezone.now()
        self.order.save(update_fields=["status", "cancelled_at"])
        self.menu.boxes_left = 10
        self.menu.save(update_fields=["boxes_left"])

        self.client.force_login(self.cook)
        self.client.post(
            reverse("tiffin:menu_edit", args=[self.menu.pk]),
            {
                "date": (self.today + timedelta(days=2)).isoformat(),
                "dish_name": "Sneaky Rename",
                "price": "105.00",
                "cutoff_at": self.cutoff_str,
                "box_limit": 4,
            },
            follow=True,
        )
        self.menu.refresh_from_db()
        self.assertEqual(self.menu.date, self.today)
        self.assertEqual(self.menu.dish_name, "Original Thali")
        self.assertEqual(self.menu.box_limit, 4)
        self.assertEqual(self.menu.boxes_left, 4)


class CookOrdersViewTests(TestCase):
    def setUp(self):
        self.cook1 = User.objects.create_user(
            username="cook_o1",
            password="Password123!",
            role=User.Role.COOK,
            phone="9876543210",
            pincode="560001",
        )
        self.cook2 = User.objects.create_user(
            username="cook_o2",
            password="Password123!",
            role=User.Role.COOK,
            phone="9876543211",
            pincode="560001",
        )
        self.customer = User.objects.create_user(
            username="cust_o1",
            password="Password123!",
            role=User.Role.CUSTOMER,
            phone="9876543212",
            pincode="560001",
        )
        self.today = timezone.localdate()
        self.menu1 = DailyMenu.objects.create(
            cook=self.cook1,
            date=self.today,
            dish_name="Cook1 Masala Dosa",
            price=Decimal("90.00"),
            cutoff_at=timezone.now() + timedelta(hours=2),
            box_limit=10,
            boxes_left=8,
        )
        self.menu2 = DailyMenu.objects.create(
            cook=self.cook2,
            date=self.today,
            dish_name="Cook2 Idli",
            price=Decimal("60.00"),
            cutoff_at=timezone.now() + timedelta(hours=2),
            box_limit=10,
            boxes_left=7,
        )
        Order.objects.create(menu=self.menu1, customer=self.customer, quantity=2)
        Order.objects.create(menu=self.menu2, customer=self.customer, quantity=3)

    def test_cook_sees_only_own_orders_for_date(self):
        self.client.force_login(self.cook1)
        resp = self.client.get(
            reverse("tiffin:cook_orders"),
            {"date": self.today.isoformat()},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Cook1 Masala Dosa")
        self.assertContains(resp, "cust_o1")
        self.assertContains(resp, "180.00")
        self.assertNotContains(resp, "Cook2 Idli")

    def test_customer_cannot_access_cook_orders(self):
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(reverse("tiffin:cook_orders")).status_code, 403)


class SampleDataTests(TestCase):
    def test_seed_sample_data_patterns_reproducibility_and_isolation(self):
        # Real user data must remain untouched when sample seeding runs
        real_cook = User.objects.create_user(
            username="real_cook_keep",
            password="Password123!",
            role=User.Role.COOK,
            phone="9876543210",
            pincode="560001",
        )
        today = timezone.localdate()
        real_menu = DailyMenu.objects.create(
            cook=real_cook,
            date=today,
            dish_name="Real Live Menu",
            price=Decimal("100.00"),
            cutoff_at=timezone.now() + timedelta(hours=2),
            box_limit=10,
            is_sample=False,
        )
        real_holiday = Holiday.objects.create(
            date=today + timedelta(days=5),
            name="Real Future Holiday",
            is_sample=False,
        )

        out1 = StringIO()
        call_command("seed_sample_data", days=180, seed=42, stdout=out1)

        # Real records preserved
        self.assertTrue(DailyMenu.objects.filter(pk=real_menu.pk, is_sample=False).exists())
        self.assertTrue(Holiday.objects.filter(pk=real_holiday.pk, is_sample=False).exists())

        sample_menus = DailyMenu.objects.filter(is_sample=True)
        sample_orders = Order.objects.filter(is_sample=True)
        sample_holidays = Holiday.objects.filter(is_sample=True)

        self.assertGreater(sample_menus.count(), 500)
        self.assertGreater(sample_orders.count(), 1000)
        self.assertGreater(sample_holidays.count(), 5)

        # All sample menus are in the past, ending yesterday
        self.assertFalse(sample_menus.filter(date__gte=today).exists())

        # Both sold-out days and missing menu days exist
        self.assertTrue(sample_menus.filter(boxes_left=0).exists())
        self.assertLess(sample_menus.count(), 4 * 180)

        # Cancelled orders exist alongside placed orders
        self.assertTrue(sample_orders.filter(status=Order.Status.CANCELLED).exists())
        self.assertTrue(sample_orders.filter(status=Order.Status.PLACED).exists())

        # Verify accounting and pattern signals across sample menus
        placed_by_menu = dict(
            sample_orders.filter(status=Order.Status.PLACED)
            .values("menu_id")
            .annotate(total=Coalesce(Sum("quantity"), 0))
            .values_list("menu_id", "total")
        )
        holiday_dates = set(sample_holidays.values_list("date", flat=True))

        weekday_vals, weekend_vals = [], []
        paneer_vals, khichdi_vals = [], []
        holiday_vals, regular_vals = [], []

        for menu in sample_menus:
            sold = placed_by_menu.get(menu.pk, 0)
            self.assertEqual(menu.boxes_left, menu.box_limit - sold)
            if menu.date.weekday() < 5:
                weekday_vals.append(sold)
            else:
                weekend_vals.append(sold)
            if menu.dish_name == "Paneer Butter Masala Meal":
                paneer_vals.append(sold)
            elif menu.dish_name == "Khichdi Kadhi":
                khichdi_vals.append(sold)
            if menu.date in holiday_dates:
                holiday_vals.append(sold)
            else:
                regular_vals.append(sold)

        self.assertGreater(sum(weekday_vals) / len(weekday_vals), sum(weekend_vals) / len(weekend_vals))
        self.assertGreater(sum(paneer_vals) / len(paneer_vals), sum(khichdi_vals) / len(khichdi_vals))
        self.assertGreater(sum(regular_vals) / len(regular_vals), sum(holiday_vals) / len(holiday_vals))

        # Re-running with the same seed is idempotent and deterministic
        first_menu_count = sample_menus.count()
        first_sold_sum = sum(placed_by_menu.values())

        out2 = StringIO()
        call_command("seed_sample_data", days=180, seed=42, stdout=out2)
        self.assertEqual(DailyMenu.objects.filter(is_sample=True).count(), first_menu_count)
        second_sold_sum = (
            Order.objects.filter(is_sample=True, status=Order.Status.PLACED)
            .aggregate(total=Coalesce(Sum("quantity"), 0))["total"]
        )
        self.assertEqual(second_sold_sum, first_sold_sum)
