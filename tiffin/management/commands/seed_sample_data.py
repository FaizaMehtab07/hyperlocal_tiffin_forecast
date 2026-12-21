import random
from collections import defaultdict
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from tiffin.models import DailyMenu, Holiday, Order

DISH_CATALOG = [
    ("Paneer Butter Masala Meal", Decimal("160.00"), 6),
    ("Veg Biryani Bowl", Decimal("150.00"), 4),
    ("Rajma Chawal", Decimal("130.00"), 2),
    ("Dal Chawal Thali", Decimal("110.00"), 0),
    ("Khichdi Kadhi", Decimal("95.00"), -4),
]

WEEKDAY_EFFECTS = {
    0: 2,   # Monday
    1: 3,   # Tuesday
    2: 4,   # Wednesday
    3: 3,   # Thursday
    4: 1,   # Friday
    5: -3,  # Saturday
    6: -6,  # Sunday
}

WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

COOK_PROFILES = [
    {"username": "sample_cook_1", "pincode": "560001", "base": 20, "limit": 28, "phone": "9000000001"},
    {"username": "sample_cook_2", "pincode": "560001", "base": 17, "limit": 24, "phone": "9000000002"},
    {"username": "sample_cook_3", "pincode": "400001", "base": 14, "limit": 21, "phone": "9000000003"},
    {"username": "sample_cook_4", "pincode": "400001", "base": 18, "limit": 25, "phone": "9000000004"},
]

HOLIDAY_NAMES = [
    "Regional Harvest Day",
    "Independence Holiday",
    "Ganesh Festival",
    "Gandhi Jayanti",
    "Dussehra Break",
    "Diwali Holiday",
    "Civic Day Off",
    "Winter Festival",
    "Community Fair Day",
    "Year-End Holiday",
]


class Command(BaseCommand):
    help = "Generate 6 months of reproducible sample menus, orders, and holidays ending yesterday."

    def add_arguments(self, parser):
        parser.add_argument(
            "--days",
            type=int,
            default=180,
            help="Number of past days ending yesterday to generate (default: 180).",
        )
        parser.add_argument(
            "--seed",
            type=int,
            default=42,
            help="Random seed for reproducibility (default: 42).",
        )

    def handle(self, *args, **options):
        days = max(1, options["days"])
        seed = options["seed"]
        rng = random.Random(seed)

        yesterday = timezone.localdate() - timedelta(days=1)
        start_date = yesterday - timedelta(days=days - 1)

        with transaction.atomic():
            # Replace only previous sample rows so real user data stays untouched.
            Order.objects.filter(is_sample=True).delete()
            DailyMenu.objects.filter(is_sample=True).delete()
            Holiday.objects.filter(is_sample=True).delete()

            cooks = []
            for idx, profile in enumerate(COOK_PROFILES):
                cook, created = User.objects.get_or_create(
                    username=profile["username"],
                    defaults={
                        "role": User.Role.COOK,
                        "pincode": profile["pincode"],
                        "phone": profile["phone"],
                    },
                )
                if created:
                    cook.set_password("SamplePass123!")
                    cook.save(update_fields=["password"])
                cooks.append((cook, profile, idx))

            customers_by_pin = {"560001": [], "400001": []}
            for i in range(1, 13):
                pincode = "560001" if i <= 6 else "400001"
                cust, created = User.objects.get_or_create(
                    username=f"sample_cust_{i}",
                    defaults={
                        "role": User.Role.CUSTOMER,
                        "pincode": pincode,
                        "phone": f"91000000{i:02d}",
                    },
                )
                if created:
                    cust.set_password("SamplePass123!")
                    cust.save(update_fields=["password"])
                customers_by_pin[pincode].append(cust)

            # Create sample holidays spread across the window (including older + recent months)
            existing_real_holidays = set(
                Holiday.objects.filter(date__range=(start_date, yesterday)).values_list("date", flat=True)
            )
            holiday_dates = {}
            fractions = [0.06, 0.14, 0.24, 0.34, 0.45, 0.56, 0.68, 0.78, 0.88, 0.94]
            holidays_to_create = []
            for name, frac in zip(HOLIDAY_NAMES, fractions):
                offset = min(days - 1, max(0, round(days * frac)))
                h_date = start_date + timedelta(days=offset)
                if h_date not in existing_real_holidays and h_date not in holiday_dates:
                    holiday_dates[h_date] = name
                    holidays_to_create.append(
                        Holiday(date=h_date, name=name, is_sample=True)
                    )
            Holiday.objects.bulk_create(holidays_to_create)
            all_holiday_dates = existing_real_holidays | set(holiday_dates.keys())

            menus_to_create = []
            menu_demand_plan = []

            for cook, profile, cook_idx in cooks:
                for day_offset in range(days):
                    current_date = start_date + timedelta(days=day_offset)
                    weekday = current_date.weekday()

                    # Cooks occasionally take days off -> missing menu (not zero sales)
                    skip_prob = 0.25 if weekday == 6 else 0.08
                    if rng.random() < skip_prob:
                        continue

                    dish_name, price, dish_effect = DISH_CATALOG[
                        (day_offset + cook_idx + rng.randint(0, len(DISH_CATALOG) - 1)) % len(DISH_CATALOG)
                    ]
                    is_holiday = current_date in all_holiday_dates
                    holiday_effect = -6 if is_holiday else 0

                    latent_demand = round(
                        profile["base"]
                        + WEEKDAY_EFFECTS[weekday]
                        + dish_effect
                        + holiday_effect
                        + rng.gauss(0, 1.8)
                    )
                    latent_demand = max(2, latent_demand)

                    box_limit = profile["limit"]
                    sold_boxes = min(latent_demand, box_limit)
                    boxes_left = box_limit - sold_boxes

                    cutoff_dt = timezone.make_aware(datetime.combine(current_date, time(11, 0)))
                    menu = DailyMenu(
                        cook=cook,
                        date=current_date,
                        dish_name=dish_name,
                        price=price,
                        cutoff_at=cutoff_dt,
                        box_limit=box_limit,
                        boxes_left=boxes_left,
                        is_sample=True,
                    )
                    menus_to_create.append(menu)
                    menu_demand_plan.append((menu, sold_boxes, profile["pincode"], cutoff_dt, is_holiday))

            DailyMenu.objects.bulk_create(menus_to_create)

            # Re-fetch menus with DB primary keys in matching order
            menu_map = {
                (m.cook_id, m.date): m
                for m in DailyMenu.objects.filter(is_sample=True)
            }

            orders_to_create = []
            weekday_totals = defaultdict(list)
            dish_totals = defaultdict(list)
            holiday_totals = []
            regular_totals = []
            sold_out_count = 0

            for unsaved_menu, sold_boxes, pincode, cutoff_dt, is_holiday in menu_demand_plan:
                menu = menu_map[(unsaved_menu.cook_id, unsaved_menu.date)]
                pin_customers = customers_by_pin[pincode]

                remaining = sold_boxes
                while remaining > 0:
                    qty = min(remaining, rng.choice([1, 1, 2, 2, 3]))
                    orders_to_create.append(
                        Order(
                            menu=menu,
                            customer=rng.choice(pin_customers),
                            quantity=qty,
                            status=Order.Status.PLACED,
                            is_sample=True,
                        )
                    )
                    remaining -= qty

                # Add occasional cancelled orders (ignored by demand target)
                if rng.random() < 0.15:
                    orders_to_create.append(
                        Order(
                            menu=menu,
                            customer=rng.choice(pin_customers),
                            quantity=1,
                            status=Order.Status.CANCELLED,
                            cancelled_at=cutoff_dt - timedelta(hours=1),
                            is_sample=True,
                        )
                    )

                weekday_totals[menu.date.weekday()].append(sold_boxes)
                dish_totals[menu.dish_name].append(sold_boxes)
                if is_holiday:
                    holiday_totals.append(sold_boxes)
                else:
                    regular_totals.append(sold_boxes)
                if menu.boxes_left == 0:
                    sold_out_count += 1

            Order.objects.bulk_create(orders_to_create, batch_size=500)

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded {len(menus_to_create)} menus, {len(orders_to_create)} orders, "
                f"and {len(holidays_to_create)} holidays ({start_date} to {yesterday}, seed={seed})."
            )
        )
        self.stdout.write(
            f"Sold-out days (boxes_left == 0): {sold_out_count} / {len(menus_to_create)} "
            f"(censored demand: true demand may exceed boxes sold)."
        )
        self.stdout.write("Average boxes sold by weekday:")
        for wd in range(7):
            vals = weekday_totals[wd]
            avg = sum(vals) / len(vals) if vals else 0.0
            self.stdout.write(f"  {WEEKDAY_NAMES[wd]}: {avg:.2f} (n={len(vals)})")
        self.stdout.write("Average boxes sold by dish:")
        for dish_name, _, _ in DISH_CATALOG:
            vals = dish_totals[dish_name]
            avg = sum(vals) / len(vals) if vals else 0.0
            self.stdout.write(f"  {dish_name}: {avg:.2f} (n={len(vals)})")
        if holiday_totals and regular_totals:
            self.stdout.write(
                f"Holiday avg: {sum(holiday_totals)/len(holiday_totals):.2f} vs "
                f"Non-holiday avg: {sum(regular_totals)/len(regular_totals):.2f}"
            )
