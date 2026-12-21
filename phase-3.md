# Phase 3: Ordering, Cancelling & Menu Order Locks

## Goal
Let customers place and cancel orders safely before the menu cut-off time without race-condition overselling or double-returning stock, let cooks inspect daily orders, and lock menu date/dish once orders exist.

## Files Created / Changed
- `tiffin/models.py` — Added `Order` (`menu`, `customer`, `quantity >= 1`, `status` = `placed`/`cancelled`, `created_at`, `cancelled_at`, `is_sample`), `total_price`, and `can_cancel()`. Scoped `DailyMenu.clean()`'s `boxes_left <= box_limit` check to creation (`_state.adding`) so edits adjust `boxes_left` transactionally first.
- `tiffin/migrations/0002_order.py` — Migration creating `Order`.
- `tiffin/admin.py` — Registered `Order` in Django Admin.
- `tiffin/forms.py` — Added `OrderForm` (`quantity >= 1`); updated `DailyMenuForm` to disable `date` and `dish_name` whenever any order (placed or cancelled) exists on that menu.
- `tiffin/views.py` & `tiffin/urls.py` — Added:
  - `order_create_view` (`POST /menus/<menu_id>/order/`): pincode check + `transaction.atomic()` + conditional `F()` decrement (`cutoff_at__gt=now`, `boxes_left__gte=quantity`) creating `Order` only if `updated == 1`.
  - `my_orders_view` (`GET /orders/`): customer's own order history (`select_related("menu", "menu__cook")`).
  - `order_cancel_view` (`POST /orders/<pk>/cancel/`): `@require_POST` + ownership check + `transaction.atomic()` conditional `Order` update (`status=PLACED`, `menu__cutoff_at__gt=now`), adding `quantity` back to `boxes_left` only if `updated == 1`.
  - `cook_orders_view` (`GET /cook/orders/`): date-filtered order view with active boxes sold, cancelled boxes, revenue, and customer details.
  - Updated `menu_edit_view` to re-check `has_any_orders` and `active_sold` inside `transaction.atomic()` with `select_for_update()`.
- `templates/base.html` & `tiffin/templates/tiffin/` — Added `order_form.html`, `my_orders.html`, `cook_orders.html`; updated `customer_menus.html`, `cook_dashboard.html`, and `menu_form.html`.
- `tiffin/tests.py` — Added 13 tests covering quantity validation, sold-out/last-box race safety, server-side cut-off enforcement on ordering and cancelling, double-cancel safety, pincode/ownership checks, menu lock rules, and cook orders view.

## Request Flow
1. **Place Order (`POST /menus/<menu_id>/order/`):** `@role_required("customer")` verifies role and checks `menu.cook.pincode == request.user.pincode` (returning `403` on mismatch). Inside `transaction.atomic()`, a conditional `.update(boxes_left=F("boxes_left") - quantity)` filters on `cutoff_at__gt=now` and `boxes_left__gte=quantity`. Only if `updated == 1` does the view create the `Order` row.
2. **Cancel Order (`POST /orders/<pk>/cancel/`):** `@require_POST` blocks GET requests; ownership is verified (`order.customer_id == request.user.id`). Inside `transaction.atomic()`, `.update(status=CANCELLED, cancelled_at=now)` filters on `status=PLACED` and `menu__cutoff_at__gt=now`. Only if `updated == 1` are boxes returned via `F("boxes_left") + order.quantity`.
3. **Edit Menu with Orders (`POST /cook/menus/<pk>/edit/`):** Form disables `date` and `dish_name` when `menu.orders.exists()`. Inside `transaction.atomic()`, `select_for_update()` enforces the lock and checks `new_limit >= active_sold` before adjusting `boxes_left` by `F("boxes_left") + delta`.

## Run Commands
```powershell
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py test -v 2
.\.venv\Scripts\python.exe manage.py runserver
```

## Interview Self-Check Questions
1. Why do we check `boxes_left__gte=quantity` inside `.update(boxes_left=F("boxes_left") - quantity)` instead of doing `if menu.boxes_left >= quantity: menu.boxes_left -= quantity; menu.save()`?
2. How does our `order_cancel_view` guarantee that double-clicking "Cancel" (sending two simultaneous POST requests) will never return the boxes twice?
3. Why did we enforce `cutoff_at > now` inside the server-side SQL update even though we already hide expired menus and disable the Cancel button in the HTML template?
