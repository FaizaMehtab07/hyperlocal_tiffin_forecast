from datetime import timedelta
from pathlib import Path

import numpy as np
from django.conf import settings
from sklearn.base import BaseEstimator, RegressorMixin
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from .features import FEATURE_COLUMNS, TARGET_COLUMN

MODEL_PATH = Path(settings.BASE_DIR) / "artifacts" / "forecast_model.joblib"

CATEGORICAL_FEATURES = ["weekday", "dish_name"]
NUMERIC_FEATURES = ["price", "holiday_flag", "same_weekday_last_week", "prev_7d_avg"]


class SameWeekdayLastWeekBaseline(BaseEstimator, RegressorMixin):
    """Predicts boxes sold on the same weekday 7 days ago.

    If the cook did not publish a menu 7 days ago (missing data, not zero sales),
    it falls back to prev_7d_avg and finally to the training-set median.
    """

    def fit(self, X, y):
        y_arr = np.asarray(y, dtype=float)
        self.train_median_ = float(np.nanmedian(y_arr))
        return self

    def predict(self, X):
        last_week = np.asarray(X["same_weekday_last_week"], dtype=float)
        prev_7d = np.asarray(X["prev_7d_avg"], dtype=float)
        fallback = np.where(np.isfinite(prev_7d), prev_7d, self.train_median_)
        return np.where(np.isfinite(last_week), last_week, fallback)


def _make_preprocessor(scale_numeric=False):
    numeric_steps = [("imputer", SimpleImputer(strategy="median", add_indicator=True))]
    if scale_numeric:
        numeric_steps.append(("scaler", StandardScaler()))

    return ColumnTransformer(
        transformers=[
            ("num", Pipeline(numeric_steps), NUMERIC_FEATURES),
            (
                "cat",
                OneHotEncoder(handle_unknown="ignore", sparse_output=False),
                CATEGORICAL_FEATURES,
            ),
        ]
    )


def build_candidate_models():
    """Return the 3 candidate models in simplicity tie-break order."""
    return [
        ("Baseline (Same Weekday Last Week)", SameWeekdayLastWeekBaseline()),
        (
            "Linear Regression",
            Pipeline(
                [
                    ("preprocessor", _make_preprocessor(scale_numeric=True)),
                    ("regressor", LinearRegression()),
                ]
            ),
        ),
        (
            "Random Forest",
            Pipeline(
                [
                    ("preprocessor", _make_preprocessor(scale_numeric=False)),
                    (
                        "regressor",
                        RandomForestRegressor(
                            n_estimators=200,
                            max_depth=8,
                            min_samples_leaf=3,
                            random_state=42,
                        ),
                    ),
                ]
            ),
        ),
    ]


def split_by_date(df, val_days=30, test_days=30):
    """Split chronologically into Train, Validation Month, and Final Test Month."""
    if df.empty:
        raise ValueError("No training rows found. Run seed_sample_data first.")

    min_date = df["date"].min()
    max_date = df["date"].max()
    test_start = max_date - timedelta(days=test_days - 1)
    val_start = test_start - timedelta(days=val_days)

    train_df = df[df["date"] < val_start].copy()
    val_df = df[(df["date"] >= val_start) & (df["date"] < test_start)].copy()
    test_df = df[df["date"] >= test_start].copy()

    if train_df.empty or val_df.empty or test_df.empty:
        raise ValueError(
            f"Need enough date span for train/val/test split (got {min_date} to {max_date})."
        )

    split_info = {
        "min_date": min_date,
        "max_date": max_date,
        "val_start": val_start,
        "test_start": test_start,
        "train_rows": len(train_df),
        "val_rows": len(val_df),
        "test_rows": len(test_df),
    }
    return train_df, val_df, test_df, split_info


def evaluate_and_select_model(df, val_days=30, test_days=30):
    """Compare models on validation month, score winner on final test month, and refit."""
    train_df, val_df, test_df, split_info = split_by_date(
        df, val_days=val_days, test_days=test_days
    )

    X_train, y_train = train_df[FEATURE_COLUMNS], train_df[TARGET_COLUMN]
    X_val, y_val = val_df[FEATURE_COLUMNS], val_df[TARGET_COLUMN]
    X_test, y_test = test_df[FEATURE_COLUMNS], test_df[TARGET_COLUMN]

    val_results = []
    for name, model in build_candidate_models():
        model.fit(X_train, y_train)
        val_preds = model.predict(X_val)
        val_mae = float(mean_absolute_error(y_val, val_preds))
        val_results.append((name, val_mae))

    best_name, best_val_mae = min(val_results, key=lambda item: item[1])

    # Refit ONLY the validation-winning model on train+val, then evaluate on final test month
    train_val_df = df[df["date"] < split_info["test_start"]]
    winner_for_test = dict(build_candidate_models())[best_name]
    winner_for_test.fit(train_val_df[FEATURE_COLUMNS], train_val_df[TARGET_COLUMN])
    test_preds = winner_for_test.predict(X_test)
    final_test_mae = float(mean_absolute_error(y_test, test_preds))

    # Also report the baseline's MAE on the final test month for reference
    baseline_for_test = SameWeekdayLastWeekBaseline()
    baseline_for_test.fit(train_val_df[FEATURE_COLUMNS], train_val_df[TARGET_COLUMN])
    baseline_test_preds = baseline_for_test.predict(X_test)
    baseline_test_mae = float(mean_absolute_error(y_test, baseline_test_preds))

    # Final production refit on all available history up to max_date
    final_model = dict(build_candidate_models())[best_name]
    final_model.fit(df[FEATURE_COLUMNS], df[TARGET_COLUMN])

    return {
        "val_results": val_results,
        "best_name": best_name,
        "best_val_mae": best_val_mae,
        "final_test_mae": final_test_mae,
        "baseline_test_mae": baseline_test_mae,
        "final_model": final_model,
        "split_info": split_info,
    }
