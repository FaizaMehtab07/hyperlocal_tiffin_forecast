# Phase 2: Daily Menus & Pincode Filtering

## Goal
Allow cooks to publish and edit daily menus (with safe stock adjustments) and allow customers to browse only **open** menus published by cooks in their own 6-digit pincode.

## Files Created / Changed
- `config/settings.py`, `config/urls.py` — Registered the `tiffin` app and included `tiffin.urls`.
- `accounts/forms.py` — Exported `apply_bootstrap_classes` so both apps reuse one form-styling helper.
- `accounts/views.py`, `accounts/urls.py`, `accounts/tests.py`, `templates/base.html` — Routed logged-in cooks to `tiffin:cook_dashboard` and customers to `tiffin:customer_menus`; removed Phase 1 placeholder views/templates.
- `tiffin/models.py` — Added `DailyMenu` (`cook`, `date`, `dish_name`, `price` as `DecimalField`, `cutoff_at`, `box_limit`, `boxes_left`, `created_at`, `is_sample`), positive validators, `UniqueConstraint(fields=["cook", "date"])`, `is_open()`, and `status_label`.
- `tiffin/migrations/0001_initial.py` — Initial `DailyMenu` migration.
- `tiffin/admin.py` — Registered `DailyMenu` in Django Admin with filters and search.
- `tiffin/forms.py` — Added `DailyMenuForm` (excludes `boxes_left` so forms never overwrite remaining stock; validates `(cook, date)` uniqueness).
- `tiffin/views.py` & `tiffin/urls.py` — Added `cook_dashboard_view`, `menu_create_view`, `menu_edit_view` (ownership check + `transaction.atomic()` + `select_for_update()` + `F("boxes_left") + delta`), and `customer_menus_view` (filtered by `cook__pincode`, `boxes_left > 0`, `cutoff_at > now`, using `select_related("cook")`).
- `tiffin/templates/tiffin/` — Added `cook_dashboard.html`, `menu_form.html`, and `customer_menus.html`.
- `tiffin/tests.py` — Added 11 tests covering model constraints, duplicate-date handling, safe `boxes_left` edits, ownership/role enforcement (`403`), and pincode/open-status filtering.

## Request Flow
1. **Cook Publishes Menu (`POST /cook/menus/new/`):** `@role_required("cook")` permits only cooks. `DailyMenuForm` validates positive `price`, positive `box_limit`, and no duplicate menu for `(cook, date)`. The view assigns `menu.cook = request.user` and `menu.boxes_left = menu.box_limit` and saves.
2. **Cook Edits Menu (`POST /cook/menus/<pk>/edit/`):** The view verifies `menu.cook_id == request.user.id` (returning `403` otherwise). Inside `transaction.atomic()`, `select_for_update()` locks the fresh row, checks `new_limit >= sold_count`, and updates `boxes_left` using `F("boxes_left") + delta` so live remaining stock is never overwritten by a stale page value.
3. **Customer Browses Menus (`GET /menus/`):** `@role_required("customer")` permits only customers. `DailyMenu.objects.select_related("cook").filter(cook__pincode=request.user.pincode, boxes_left__gt=0, cutoff_at__gt=now)` fetches matching open menus in one SQL query with the cook's details.

## Run Commands
```powershell
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py test -v 2
.\.venv\Scripts\python.exe manage.py runserver
```

## Interview Self-Check Questions
1. In `menu_edit_view`, why did we exclude `boxes_left` from `DailyMenuForm` and adjust it inside `transaction.atomic()` using `F("boxes_left") + delta` instead of calling `form.save()`?
2. Why did we add `.select_related("cook")` in `customer_menus_view`, and what SQL problem does it prevent?
3. Why did we add a database-level `UniqueConstraint(fields=["cook", "date"])` in `DailyMenu.Meta` when `DailyMenuForm.clean()` already checks for duplicate menus on the same date?
