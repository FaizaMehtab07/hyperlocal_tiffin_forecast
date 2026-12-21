# Phase 5: Forecasting Model & Chronological Evaluation

## Goal
Build a leak-free feature engineering pipeline, compare a same-weekday-last-week baseline against Linear Regression and Random Forest on a chronological validation month, evaluate the winning model on a separate final test month using MAE, and save the trained model with `joblib` outside Git.

## Files Created / Changed
- `config/settings.py` — Registered the `forecasting` app.
- `forecasting/features.py` — Shared feature builder (`_compute_lag_features`, `build_training_dataframe`, `build_features_for_cook_date`) computing target (`Order.Status.PLACED` box sum) and strictly evening-before features (`weekday`, `dish_name`, `price`, `holiday_flag`, `same_weekday_last_week`, `prev_7d_avg`). Missing menu days are kept as `NaN` rather than zero sales.
- `forecasting/modeling.py` — `SameWeekdayLastWeekBaseline` (falls back to `prev_7d_avg` when `d-7` had no menu), scikit-learn `Pipeline`s for `LinearRegression` and `RandomForestRegressor` with `SimpleImputer(strategy="median", add_indicator=True)` and `OneHotEncoder(handle_unknown="ignore")`, chronological `split_by_date()`, and `evaluate_and_select_model()`.
- `forecasting/management/commands/train_forecast_model.py` — Management command printing dataset summary, sold-out day count/percentage, Validation MAE comparison table, honest winner selection, separate Final Test Month MAE, and saving `artifacts/forecast_model.joblib` (gitignored).
- `forecasting/tests.py` — Automated tests for zero leakage, cancelled-order exclusion, missing-day `NaN` handling, chronological date splitting, unseen-dish handling, `joblib` saving, and baseline-win reporting.

## How Missing Menu Days & Splits Are Handled
1. **Missing Days != Zero Sales:** `_compute_lag_features()` treats a day without a `DailyMenu` as missing (`NaN`), not `0`. `prev_7d_avg` averages only the open menu days in `[d-7 .. d-1]`. When `same_weekday_last_week` is `NaN`, the Baseline falls back to `prev_7d_avg` (then train median), and the ML pipelines use `SimpleImputer(strategy="median", add_indicator=True)` fitted only on the training split.
2. **3-Way Chronological Split:**
   - **Train (`< val_start`):** Fits all 3 candidates (`Baseline`, `LinearRegression`, `RandomForestRegressor`).
   - **Validation Month (`val_start .. test_start - 1`):** Compares MAE and selects the winning model without touching the test month.
   - **Final Test Month (`>= test_start`):** Refits ONLY the selected winner on `train + val` and reports its unbiased MAE on the held-out final month.
   - **Saved Artifact:** Refits the selected winner on all available data and saves to `artifacts/forecast_model.joblib`.

## Run Commands
```powershell
.\.venv\Scripts\python.exe manage.py train_forecast_model
.\.venv\Scripts\python.exe manage.py test -v 2
```

## Interview Self-Check Questions
1. Why must we split demand forecasting data chronologically by date (and use a separate validation month plus a separate final test month) instead of calling `train_test_split(..., shuffle=True)`?
2. Why did we distinguish a missing `DailyMenu` day (`NaN`) from an open menu with `0` orders (`0`), and how do both our Baseline and ML Pipelines handle missing days without leakage?
3. Why did `Linear Regression` outperform `Random Forest` and the `Baseline` on this dataset, and why should a training command never run inside a Django web view?
