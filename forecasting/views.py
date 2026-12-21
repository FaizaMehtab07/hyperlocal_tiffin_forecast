from datetime import timedelta

from django.shortcuts import render
from django.utils import timezone

from accounts.decorators import role_required
from accounts.models import User
from tiffin.models import DailyMenu

from .forms import ForecastForm
from .predictor import predict_demand_for_cook


@role_required(User.Role.COOK)
def forecast_view(request):
    """Allow a cook to forecast tomorrow's boxes using the pre-trained joblib model."""
    tomorrow = timezone.localdate() + timedelta(days=1)
    cook_dishes = list(
        DailyMenu.objects.filter(cook=request.user)
        .values_list("dish_name", flat=True)
        .distinct()
        .order_by("dish_name")
    )
    sold_out_total = DailyMenu.objects.filter(cook=request.user, boxes_left=0).count()
    result = None

    if request.method == "POST":
        form = ForecastForm(request.POST)
        if form.is_valid():
            result = predict_demand_for_cook(
                cook=request.user,
                target_date=form.cleaned_data["target_date"],
                dish_name=form.cleaned_data["dish_name"],
                price=form.cleaned_data["price"],
            )
    else:
        initial = {"target_date": tomorrow}
        tomorrow_menu = DailyMenu.objects.filter(cook=request.user, date=tomorrow).first()
        if tomorrow_menu is not None:
            initial["dish_name"] = tomorrow_menu.dish_name
            initial["price"] = tomorrow_menu.price
        form = ForecastForm(initial=initial)

    return render(
        request,
        "forecasting/forecast.html",
        {
            "form": form,
            "result": result,
            "cook_dishes": cook_dishes,
            "sold_out_total": sold_out_total,
        },
    )
