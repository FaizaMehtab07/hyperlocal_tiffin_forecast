import tempfile
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import joblib
import numpy as np
import pandas as pd
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from tiffin.models import DailyMenu, Holiday, Order

from .features import build_features_for_cook_date, build_training_dataframe
from .modeling import SameWeekdayLastWeekBaseline, evaluate_and_select_model, split_by_date


class FeatureLeakageAndMissingDataTests(TestCase):
    def setUp(self):
        self.cook = User.objects.create_user(
            username="fc_cook",
            password="Password123!",
            role=User.Role.COOK,
            phone="9876543210",
            pincode="560001",
        )
        self.customer = User.objects.create_user(
            username="fc_cust",
            password="Password123!",
            role=User.Role.CUSTOMER,
            phone="9876543211",
            pincode="560001",
        )
        self.start = date(2026, 7, 1)

    def _add_menu_with_sales(self, menu_date, dish_name, sold_qty, cancelled_qty=0, box_limit=20):
        cutoff = timezone.make_aware(datetime.combine(menu_date, time(11, 0)))
        menu = DailyMenu.objects.create(
            cook=self.cook,
            date=menu_date,
            dish_name=dish_name,
            price=Decimal("120.00"),
            cutoff_at=cutoff,
            box_limit=box_limit,
            boxes_left=max(box_limit - sold_qty, 0),
        )
        if sold_qty > 0:
            Order.objects.create(
                menu=menu,
                customer=self.customer,
                quantity=sold_qty,
                status=Order.Status.PLACED,
            )
        if cancelled_qty > 0:
            Order.objects.create(
                menu=menu,
                customer=self.customer,
                quantity=cancelled_qty,
                status=Order.Status.CANCELLED,
                cancelled_at=cutoff - timedelta(hours=1),
            )
        return menu

    def test_cancelled_orders_excluded_and_missing_days_are_nan_not_zero(self):
        # Publish menus on days 0, 2, 4, 5, 6 (skipping day 1 and day 3; day 0 is d-7 for day 7)
        # Wait: make day 0 MISSING and publish on days 1, 2, 3, 4, 5, 6 so d-7 (day 0) has no menu!
        sales_by_offset = {1: 10, 2: 14, 3: 12, 5: 16, 6: 18}
        for offset, qty in sales_by_offset.items():
            self._add_menu_with_sales(
                self.start + timedelta(days=offset),
                "Dal Thali",
                sold_qty=qty,
                cancelled_qty=5,
            )

        target_date = self.start + timedelta(days=7)
        self._add_menu_with_sales(target_date, "Rajma Chawal", sold_qty=15, cancelled_qty=7)

        df = build_training_dataframe(min_prior_menus=5)
        self.assertEqual(len(df), 1)
        row = df.iloc[0]

        # Target ignores cancelled orders (15, not 22)
        self.assertEqual(row["boxes_sold"], 15)
        # d-7 (day 0) had no menu -> NaN (not 0.0!)
        self.assertTrue(np.isnan(row["same_weekday_last_week"]))
        # Average of the 5 open menu days in [d-7..d-1] (divides by 5, not 7!)
        expected_avg = sum(sales_by_offset.values()) / len(sales_by_offset)
        self.assertAlmostEqual(row["prev_7d_avg"], expected_avg)

        # Baseline falls back to prev_7d_avg when same_weekday_last_week is NaN
        baseline = SameWeekdayLastWeekBaseline()
        baseline.fit(df[["same_weekday_last_week", "prev_7d_avg"]], df["boxes_sold"])
        pred = baseline.predict(df[["same_weekday_last_week", "prev_7d_avg"]])[0]
        self.assertAlmostEqual(pred, expected_avg)

    def test_no_leakage_from_target_or_future_dates(self):
        for offset in range(7):
            self._add_menu_with_sales(
                self.start + timedelta(days=offset),
                "Dal Thali",
                sold_qty=10 + offset,
            )

        target_date = self.start + timedelta(days=7)
        target_menu = self._add_menu_with_sales(target_date, "Paneer Meal", sold_qty=5)

        before = build_features_for_cook_date(
            self.cook, target_date, "Paneer Meal", Decimal("160.00")
        )["features_df"].iloc[0]

        # Mutate target day sales AND add a huge future menu on target_date + 1
        Order.objects.create(
            menu=target_menu,
            customer=self.customer,
            quantity=12,
            status=Order.Status.PLACED,
        )
        self._add_menu_with_sales(
            target_date + timedelta(days=1),
            "Future Feast",
            sold_qty=50,
            box_limit=60,
        )

        after = build_features_for_cook_date(
            self.cook, target_date, "Paneer Meal", Decimal("160.00")
        )["features_df"].iloc[0]

        self.assertEqual(before["same_weekday_last_week"], after["same_weekday_last_week"])
        self.assertEqual(before["prev_7d_avg"], after["prev_7d_avg"])


class ChronologicalSplitAndTrainingTests(TestCase):
    def test_chronological_split_has_no_date_overlap(self):
        start = date(2026, 7, 1)
        rows = [
            {
                "cook_id": 1,
                "date": start + timedelta(days=i),
                "weekday": (start + timedelta(days=i)).weekday(),
                "dish_name": "Dal",
                "price": 100.0,
                "holiday_flag": 0,
                "same_weekday_last_week": 12.0,
                "prev_7d_avg": 12.0,
                "boxes_sold": 12,
                "is_sold_out": False,
            }
            for i in range(100)
        ]
        df = pd.DataFrame(rows)
        train_df, val_df, test_df, _ = split_by_date(df, val_days=30, test_days=30)

        self.assertEqual(len(train_df), 40)
        self.assertEqual(len(val_df), 30)
        self.assertEqual(len(test_df), 30)
        self.assertLess(train_df["date"].max(), val_df["date"].min())
        self.assertLess(val_df["date"].max(), test_df["date"].min())

    def test_train_forecast_model_command_and_joblib_artifact(self):
        call_command("seed_sample_data", days=120, seed=42, stdout=StringIO())

        with tempfile.TemporaryDirectory() as tmpdir:
            artifact_path = Path(tmpdir) / "forecast_model.joblib"
            out = StringIO()
            with patch(
                "forecasting.management.commands.train_forecast_model.MODEL_PATH",
                artifact_path,
            ):
                call_command("train_forecast_model", val_days=25, test_days=25, stdout=out)

            output_text = out.getvalue()
            self.assertIn("Validation MAE", output_text)
            self.assertIn("Baseline (Same Weekday Last Week)", output_text)
            self.assertIn("Linear Regression", output_text)
            self.assertIn("Random Forest", output_text)
            self.assertIn("Final Test Month", output_text)
            self.assertTrue(artifact_path.exists())

            bundle = joblib.load(artifact_path)
            self.assertIn("model", bundle)
            self.assertIn("model_name", bundle)
            self.assertIn("final_test_mae", bundle)

            # Model handles a brand-new unseen dish gracefully
            unseen_df = pd.DataFrame(
                [
                    {
                        "weekday": 2,
                        "dish_name": "Brand New Special Thali",
                        "price": 140.0,
                        "holiday_flag": 0,
                        "same_weekday_last_week": 18.0,
                        "prev_7d_avg": 17.5,
                    }
                ]
            )
            pred = bundle["model"].predict(unseen_df)[0]
            self.assertGreater(pred, 0)

    def test_baseline_can_win_honestly_on_pure_weekly_repeat_data(self):
        start = date(2026, 7, 1)
        # Pure weekly repeating pattern shifted upward in later weeks:
        # Linear Regression / RF on global trend don't extrapolate level shifts as cleanly as exact 7d lag
        rows = []
        for i in range(95):
            d = start + timedelta(days=i)
            weekly_pattern = [10, 20, 15, 25, 12, 8, 6][d.weekday()] + (i // 30) * 15
            last_week = [10, 20, 15, 25, 12, 8, 6][d.weekday()] + (max(i - 7, 0) // 30) * 15
            rows.append(
                {
                    "cook_id": 1,
                    "date": d,
                    "weekday": d.weekday(),
                    "dish_name": "Dal",
                    "price": 100.0,
                    "holiday_flag": 0,
                    "same_weekday_last_week": float(last_week),
                    "prev_7d_avg": 14.0,
                    "boxes_sold": weekly_pattern,
                    "is_sold_out": False,
                }
            )
        df = pd.DataFrame(rows)
        results = evaluate_and_select_model(df, val_days=25, test_days=25)
        self.assertTrue(results["best_name"].startswith("Baseline"))


class ForecastDashboardViewTests(TestCase):
    def setUp(self):
        self.tomorrow = timezone.localdate() + timedelta(days=1)

    def test_cook_sees_forecast_known_and_new_dish_without_training(self):
        call_command("seed_sample_data", days=120, seed=42, stdout=StringIO())
        cook = User.objects.get(username="sample_cook_1")

        with tempfile.TemporaryDirectory() as tmpdir:
            artifact_path = Path(tmpdir) / "forecast_model.joblib"
            with patch(
                "forecasting.management.commands.train_forecast_model.MODEL_PATH",
                artifact_path,
            ):
                call_command(
                    "train_forecast_model",
                    val_days=25,
                    test_days=25,
                    stdout=StringIO(),
                )

            self.client.force_login(cook)
            with (
                patch("forecasting.predictor.MODEL_PATH", artifact_path),
                patch(
                    "forecasting.modeling.evaluate_and_select_model",
                    side_effect=AssertionError("Web request must never train models"),
                ),
            ):
                # Known dish
                resp_known = self.client.post(
                    reverse("forecasting:forecast"),
                    {
                        "target_date": self.tomorrow.isoformat(),
                        "dish_name": "Paneer Butter Masala Meal",
                        "price": "160.00",
                    },
                )
                self.assertEqual(resp_known.status_code, 200)
                self.assertContains(resp_known, "boxes")
                self.assertContains(resp_known, "Paneer Butter Masala Meal")
                self.assertNotContains(resp_known, "New dish note:")

                # Unseen / brand-new dish still predicts and shows New dish note
                resp_new = self.client.post(
                    reverse("forecasting:forecast"),
                    {
                        "target_date": self.tomorrow.isoformat(),
                        "dish_name": "Kashmiri Dum Aloo",
                        "price": "145.00",
                    },
                )
                self.assertEqual(resp_new.status_code, 200)
                self.assertContains(resp_new, "boxes")
                self.assertContains(resp_new, "New dish note:")
                self.assertContains(resp_new, "Sold-out history note:")

    def test_cook_with_too_little_history_sees_not_enough_data_yet(self):
        new_cook = User.objects.create_user(
            username="brand_new_cook",
            password="Password123!",
            role=User.Role.COOK,
            phone="9876543219",
            pincode="560001",
        )
        # Only 2 prior menus (below minimum threshold of 5)
        for offset in (1, 2):
            d = timezone.localdate() - timedelta(days=offset)
            DailyMenu.objects.create(
                cook=new_cook,
                date=d,
                dish_name="Poha",
                price=Decimal("70.00"),
                cutoff_at=timezone.now() - timedelta(days=offset),
                box_limit=10,
            )

        self.client.force_login(new_cook)
        resp = self.client.post(
            reverse("forecasting:forecast"),
            {
                "target_date": self.tomorrow.isoformat(),
                "dish_name": "Poha",
                "price": "70.00",
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Not enough data yet")

    def test_customer_and_anonymous_cannot_access_forecast(self):
        anon_resp = self.client.get(reverse("forecasting:forecast"))
        self.assertEqual(anon_resp.status_code, 302)

        customer = User.objects.create_user(
            username="fc_view_cust",
            password="Password123!",
            role=User.Role.CUSTOMER,
            phone="9876543218",
            pincode="560001",
        )
        self.client.force_login(customer)
        self.assertEqual(self.client.get(reverse("forecasting:forecast")).status_code, 403)
