# Phase 4: Holidays & Sample Historical Dataset

## Goal
Add the `Holiday` model and build a reproducible Django management command (`seed_sample_data`) that generates 6 past months of cook menus, orders, and holidays ending yesterday, with clear weekday, dish, and holiday patterns, random noise, missing-menu days, and flagged sold-out days.

## Files Created / Changed
- `tiffin/models.py` — Added `Holiday` (`date` unique, `name`, `is_sample`) and `DailyMenu.is_sold_out` property (`boxes_left == 0`).
- `tiffin/migrations/0003_holiday.py` — Migration creating `Holiday`.
- `tiffin/admin.py` — Registered `Holiday` in Django Admin.
- `tiffin/management/__init__.py`, `tiffin/management/commands/__init__.py`, `tiffin/management/commands/seed_sample_data.py` — Management command generating 180 days (default, ending yesterday) for 4 sample cooks and 12 sample customers across 2 pincodes (`560001`, `400001`) using `random.Random(42)`, marking all generated `DailyMenu`, `Order`, and `Holiday` records with `is_sample=True`.
- `tiffin/tests.py` — Added `SampleDataTests` verifying real-data preservation, past-only dates ending yesterday, sold-out and missing-menu days, cancelled vs. placed orders, accounting consistency (`boxes_left == box_limit - sold`), weekday/dish/holiday demand signals, and deterministic re-runs.

## How `seed_sample_data` Works
1. **Isolated Reset:** Inside `transaction.atomic()`, deletes only `is_sample=True` `Order`, `DailyMenu`, and `Holiday` rows so real user data is never touched.
2. **Cook & Dish Demand Signals:** Combines each cook's baseline, weekday effects (`Mon–Thu` higher, `Sat–Sun` lower), dish effects (`Paneer Butter Masala Meal` +6 down to `Khichdi Kadhi` -4), holiday effect (`-6`), and Gaussian noise (`sigma=1.8`).
3. **Missing Menus vs. Zero Sales:** Cooks occasionally skip publishing a menu (~8% Mon–Sat, ~25% Sun). Those skipped days are genuinely absent from `DailyMenu` so Phase 5/6 treats them as missing data rather than zero demand.
4. **Sold-Out Days (Censored Demand):** `sold_boxes = min(latent_demand, box_limit)`. When demand hits `box_limit`, `boxes_left` becomes `0` (`134 / 651` menus in the default seed), demonstrating censored demand where true interest may have exceeded available boxes.
5. **Cancelled Orders:** Adds ~15% sample `Order` rows with `status="cancelled"` so Phase 5 can prove cancelled orders are excluded from the demand target.

## Run Commands
```powershell
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py seed_sample_data
.\.venv\Scripts\python.exe manage.py test -v 2
```

## Interview Self-Check Questions
1. Why is a sold-out day (`boxes_left == 0`) a limitation (called **demand censoring**) when training a demand forecasting model on `boxes_sold`?
2. Why did we mark generated `DailyMenu`, `Order`, and `Holiday` records with `is_sample=True` and delete only `is_sample=True` records before re-seeding?
3. Why did we use a fixed seed with `random.Random(seed)` and include some skipped days with no menu instead of generating every single day?
