from datetime import timedelta

import joblib
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from forecasting.features import (
    FEATURE_COLUMNS,
    MIN_PRIOR_MENUS,
    TARGET_COLUMN,
    build_training_dataframe,
)
from forecasting.modeling import MODEL_PATH, evaluate_and_select_model


class Command(BaseCommand):
    help = "Train and compare demand forecast models chronologically, then save the winner."

    def add_arguments(self, parser):
        parser.add_argument(
            "--val-days",
            type=int,
            default=30,
            help="Number of days in the validation month (default: 30).",
        )
        parser.add_argument(
            "--test-days",
            type=int,
            default=30,
            help="Number of days in the final test month (default: 30).",
        )

    def handle(self, *args, **options):
        df = build_training_dataframe()
        if df.empty:
            raise CommandError("No training data available. Run `manage.py seed_sample_data` first.")

        try:
            results = evaluate_and_select_model(
                df,
                val_days=options["val_days"],
                test_days=options["test_days"],
            )
        except ValueError as exc:
            raise CommandError(str(exc)) from exc

        split = results["split_info"]
        sold_out_count = int(df["is_sold_out"].sum())
        total_rows = len(df)
        sold_out_pct = (sold_out_count / total_rows) * 100.0
        missing_last_week = int(df["same_weekday_last_week"].isna().sum())

        val_end = split["test_start"] - timedelta(days=1)
        avg_boxes_per_cook_day = float(df[TARGET_COLUMN].mean())
        self.stdout.write("=== Dataset Summary ===")
        self.stdout.write(f"Rows after minimum history filter: {total_rows} across {df['cook_id'].nunique()} cook(s)")
        self.stdout.write(f"Average boxes sold per cook per day: {avg_boxes_per_cook_day:.2f}")
        self.stdout.write(f"Date range: {split['min_date']} to {split['max_date']}")
        self.stdout.write(
            f"Train: < {split['val_start']} ({split['train_rows']} rows) | "
            f"Validation: {split['val_start']}..{val_end} ({split['val_rows']} rows) | "
            f"Final Test: >= {split['test_start']} ({split['test_rows']} rows)"
        )
        self.stdout.write(
            f"Missing same-weekday-last-week (cook off 7d ago): {missing_last_week} / {total_rows}"
        )
        self.stdout.write(
            f"Sold-out days flagged: {sold_out_count} / {total_rows} ({sold_out_pct:.1f}%) "
            "[Limitation: true demand may exceed boxes sold on sold-out days]"
        )

        self.stdout.write("\n=== Validation Month Model Comparison (MAE - lower is better) ===")
        self.stdout.write(f"{'Model':<38} | {'Validation MAE':>14}")
        self.stdout.write("-" * 57)
        for name, mae in results["val_results"]:
            marker = "  <-- BEST" if name == results["best_name"] else ""
            self.stdout.write(f"{name:<38} | {mae:>14.3f}{marker}")

        best_name = results["best_name"]
        if best_name.startswith("Baseline"):
            self.stdout.write(
                self.style.WARNING(
                    f"\nHonest verdict: The simple baseline ({best_name}) won on the validation month."
                )
            )
        else:
            self.stdout.write(
                self.style.SUCCESS(
                    f"\nSelected model (lowest Validation MAE): {best_name}"
                )
            )

        self.stdout.write(
            f"Baseline MAE on separate Final Test Month ({split['test_start']}..{split['max_date']}): "
            f"{results['baseline_test_mae']:.3f} boxes"
        )
        self.stdout.write(
            f"Selected model MAE on separate Final Test Month ({split['test_start']}..{split['max_date']}): "
            f"{results['final_test_mae']:.3f} boxes"
        )

        MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
        artifact = {
            "model": results["final_model"],
            "model_name": best_name,
            "feature_columns": FEATURE_COLUMNS,
            "min_prior_menus": MIN_PRIOR_MENUS,
            "val_results": results["val_results"],
            "best_val_mae": results["best_val_mae"],
            "final_test_mae": results["final_test_mae"],
            "sold_out_count": sold_out_count,
            "total_rows": total_rows,
            "trained_at": timezone.now().isoformat(),
        }
        joblib.dump(artifact, MODEL_PATH)
        self.stdout.write(self.style.SUCCESS(f"Saved model artifact to {MODEL_PATH}"))
