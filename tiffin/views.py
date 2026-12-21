from datetime import date
from decimal import Decimal

from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models import F, Sum
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.decorators import role_required
from accounts.models import User

from .forms import DailyMenuForm, OrderForm
from .models import DailyMenu, Order


@role_required(User.Role.COOK)
def cook_dashboard_view(request):
    """Show the logged-in cook's published daily menus."""
    menus = DailyMenu.objects.filter(cook=request.user).order_by("-date")
    return render(request, "tiffin/cook_dashboard.html", {"menus": menus})


@role_required(User.Role.COOK)
def menu_create_view(request):
    """Allow a cook to publish a new daily menu."""
    if request.method == "POST":
        form = DailyMenuForm(request.POST, cook=request.user)
        if form.is_valid():
            menu = form.save(commit=False)
            menu.cook = request.user
            menu.boxes_left = menu.box_limit
            try:
                menu.save()
            except IntegrityError:
                form.add_error("date", "You already have a menu published for this date.")
            else:
                messages.success(request, "Daily menu published.")
                return redirect("tiffin:cook_dashboard")
    else:
        form = DailyMenuForm(
            cook=request.user,
            initial={"date": timezone.localdate()},
        )

    return render(
        request,
        "tiffin/menu_form.html",
        {"form": form, "is_edit": False},
    )


@role_required(User.Role.COOK)
def menu_edit_view(request, pk):
    """Allow a cook to edit only their own menu with order-lock and stock safety."""
    menu = get_object_or_404(DailyMenu, pk=pk)
    if menu.cook_id != request.user.id:
        return render(request, "403.html", status=403)

    if request.method == "POST":
        form = DailyMenuForm(request.POST, instance=menu, cook=request.user)
        if form.is_valid():
            try:
                with transaction.atomic():
                    locked_menu = DailyMenu.objects.select_for_update().get(
                        pk=menu.pk,
                        cook=request.user,
                    )
                    has_any_orders = locked_menu.orders.exists()
                    active_sold = locked_menu.orders.filter(
                        status=Order.Status.PLACED
                    ).aggregate(total=Coalesce(Sum("quantity"), 0))["total"]
                    min_allowed_limit = max(
                        active_sold,
                        locked_menu.box_limit - locked_menu.boxes_left,
                    )

                    new_date = form.cleaned_data["date"]
                    new_dish = form.cleaned_data["dish_name"]
                    new_limit = form.cleaned_data["box_limit"]

                    if has_any_orders and (
                        new_date != locked_menu.date or new_dish != locked_menu.dish_name
                    ):
                        form.add_error(
                            None,
                            "Date and dish cannot change once orders exist for this menu.",
                        )
                    elif new_limit < min_allowed_limit:
                        form.add_error(
                            "box_limit",
                            f"Box limit cannot be less than {min_allowed_limit} active box(es) sold.",
                        )
                    else:
                        delta = new_limit - locked_menu.box_limit
                        update_fields = {
                            "price": form.cleaned_data["price"],
                            "cutoff_at": form.cleaned_data["cutoff_at"],
                            "box_limit": new_limit,
                            "boxes_left": F("boxes_left") + delta,
                        }
                        if not has_any_orders:
                            update_fields["date"] = new_date
                            update_fields["dish_name"] = new_dish

                        DailyMenu.objects.filter(pk=locked_menu.pk).update(**update_fields)
                        messages.success(request, "Daily menu updated.")
                        return redirect("tiffin:cook_dashboard")
            except IntegrityError:
                form.add_error("date", "You already have a menu published for this date.")
    else:
        form = DailyMenuForm(instance=menu, cook=request.user)

    return render(
        request,
        "tiffin/menu_form.html",
        {"form": form, "is_edit": True, "menu": menu},
    )


@role_required(User.Role.COOK)
def cook_orders_view(request):
    """Show orders placed for the cook's menu on a selected date."""
    raw_date = request.GET.get("date", "").strip()
    try:
        selected_date = date.fromisoformat(raw_date) if raw_date else timezone.localdate()
    except ValueError:
        selected_date = timezone.localdate()

    menu = DailyMenu.objects.filter(cook=request.user, date=selected_date).first()
    orders = []
    active_boxes = 0
    cancelled_boxes = 0
    active_revenue = Decimal("0.00")

    if menu is not None:
        orders = list(menu.orders.select_related("customer").order_by("-created_at"))
        for order in orders:
            if order.status == Order.Status.PLACED:
                active_boxes += order.quantity
                active_revenue += order.total_price
            else:
                cancelled_boxes += order.quantity

    recent_dates = list(
        DailyMenu.objects.filter(cook=request.user)
        .order_by("-date")
        .values_list("date", flat=True)[:10]
    )

    return render(
        request,
        "tiffin/cook_orders.html",
        {
            "selected_date": selected_date,
            "menu": menu,
            "orders": orders,
            "active_boxes": active_boxes,
            "cancelled_boxes": cancelled_boxes,
            "active_revenue": active_revenue,
            "recent_dates": recent_dates,
        },
    )


@role_required(User.Role.CUSTOMER)
def customer_menus_view(request):
    """Show only open menus from cooks in the customer's pincode."""
    now = timezone.now()
    menus = (
        DailyMenu.objects.select_related("cook")
        .filter(
            cook__pincode=request.user.pincode,
            boxes_left__gt=0,
            cutoff_at__gt=now,
        )
        .order_by("date", "cutoff_at", "cook__username")
    )
    return render(request, "tiffin/customer_menus.html", {"menus": menus})


@role_required(User.Role.CUSTOMER)
def order_create_view(request, menu_id):
    """Place an order atomically before cut-off without ever overselling the last box."""
    menu = get_object_or_404(DailyMenu.objects.select_related("cook"), pk=menu_id)
    if menu.cook.pincode != request.user.pincode:
        return render(request, "403.html", status=403)

    if request.method == "POST":
        form = OrderForm(request.POST, max_boxes=menu.boxes_left)
        if form.is_valid():
            quantity = form.cleaned_data["quantity"]
            with transaction.atomic():
                now = timezone.now()
                updated = DailyMenu.objects.filter(
                    pk=menu.pk,
                    cook__pincode=request.user.pincode,
                    cutoff_at__gt=now,
                    boxes_left__gte=quantity,
                ).update(boxes_left=F("boxes_left") - quantity)

                if updated == 1:
                    Order.objects.create(
                        menu=menu,
                        customer=request.user,
                        quantity=quantity,
                        status=Order.Status.PLACED,
                    )
                    messages.success(
                        request,
                        f"Order placed: {quantity} x {menu.dish_name}.",
                    )
                    return redirect("tiffin:my_orders")

            menu.refresh_from_db()
            if menu.cutoff_at <= timezone.now():
                form.add_error(None, "Sorry, the cut-off time for this menu has passed.")
            elif menu.boxes_left == 0:
                form.add_error(None, "Sorry, this menu is sold out.")
            else:
                form.add_error(
                    "quantity",
                    f"Only {menu.boxes_left} box(es) left.",
                )
    else:
        form = OrderForm(max_boxes=menu.boxes_left)

    return render(
        request,
        "tiffin/order_form.html",
        {"menu": menu, "form": form, "is_open": menu.is_open()},
    )


@role_required(User.Role.CUSTOMER)
def my_orders_view(request):
    """Display the logged-in customer's order history."""
    now = timezone.now()
    orders = list(
        Order.objects.select_related("menu", "menu__cook")
        .filter(customer=request.user)
        .order_by("-created_at")
    )
    for order in orders:
        order.is_cancellable = order.can_cancel(now)
    return render(request, "tiffin/my_orders.html", {"orders": orders})


@role_required(User.Role.CUSTOMER)
@require_POST
def order_cancel_view(request, pk):
    """Cancel an order atomically before cut-off without returning boxes twice."""
    order = get_object_or_404(Order.objects.select_related("menu"), pk=pk)
    if order.customer_id != request.user.id:
        return render(request, "403.html", status=403)

    with transaction.atomic():
        now = timezone.now()
        updated = Order.objects.filter(
            pk=order.pk,
            customer=request.user,
            status=Order.Status.PLACED,
            menu__cutoff_at__gt=now,
        ).update(
            status=Order.Status.CANCELLED,
            cancelled_at=now,
        )
        if updated == 1:
            DailyMenu.objects.filter(pk=order.menu_id).update(
                boxes_left=F("boxes_left") + order.quantity
            )
            messages.success(request, "Order cancelled and boxes returned.")
            return redirect("tiffin:my_orders")

    order.refresh_from_db()
    if order.status == Order.Status.CANCELLED:
        messages.warning(request, "This order was already cancelled.")
    else:
        messages.error(request, "Cannot cancel an order after the cut-off time.")
    return redirect("tiffin:my_orders")
