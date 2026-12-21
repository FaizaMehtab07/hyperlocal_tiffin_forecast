from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models import F
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.decorators import role_required
from accounts.models import User

from .forms import DailyMenuForm
from .models import DailyMenu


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
    """Allow a cook to edit only their own menu and adjust boxes_left safely."""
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
                    sold_count = locked_menu.box_limit - locked_menu.boxes_left
                    new_limit = form.cleaned_data["box_limit"]
                    if new_limit < sold_count:
                        form.add_error(
                            "box_limit",
                            f"Box limit cannot be less than {sold_count} box(es) already sold.",
                        )
                    else:
                        delta = new_limit - locked_menu.box_limit
                        DailyMenu.objects.filter(pk=locked_menu.pk).update(
                            date=form.cleaned_data["date"],
                            dish_name=form.cleaned_data["dish_name"],
                            price=form.cleaned_data["price"],
                            cutoff_at=form.cleaned_data["cutoff_at"],
                            box_limit=new_limit,
                            boxes_left=F("boxes_left") + delta,
                        )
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
