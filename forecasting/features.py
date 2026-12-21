from collections import defaultdict
from datetime import timedelta

import numpy as np
import pandas as pd
from django.db.models import Sum
from django.db.models.functions import Coalesce

from tiffin.models import DailyMenu, Holiday, Order

FEATURE_COLUMNS = [
    "weekday",
    "dish_name",
    "price",
    "holiday_flag",
    "same_weekday_last_week",
    "prev_7d_avg",
]
TARGET_COLUMN = "boxes_sold"
MIN_PRIOR_MENUS = 5


def _compute_lag_features(history_by_date, target_date):
    """Compute strictly past lag features for target_date from prior menus only.

    Days where the cook published no menu are treated as missing data (NaN),
    never as zero sales.
    """
    prior_dates = [d for d in history_by_date if d < target_date]
    last_week_date = target_date - timedelta(days=7)
    last_week_entry = history_by_date.get(last_week_date) if last_week_date < target_date else None
    same_weekday_last_week = (
        float(last_week_entry["boxes_sold"]) if last_week_entry is not None else np.nan
    )

    recent_entries = [
        history_by_date[target_date - timedelta(days=offset)]
        for offset in range(1, 8)
        if (target_date - timedelta(days=offset)) in history_by_date
    ]
    if recent_entries:
        prev_7d_avg = float(
            sum(item["boxes_sold"] for item in recent_entries) / len(recent_entries)
        )
    else:
        prev_7d_avg = np.nan

    recent_sold_out_count = sum(1 for item in recent_entries if item["is_sold_out"])
    return {
        "same_weekday_last_week": same_weekday_last_week,
        "prev_7d_avg": prev_7d_avg,
        "prior_menu_count": len(prior_dates),
        "recent_7d_count": len(recent_entries),
        "recent_sold_out_count": recent_sold_out_count,
    }


def _placed_boxes_by_menu(menu_ids):
    """Sum non-cancelled (placed) order quantities keyed by menu_id."""
    if not menu_ids:
        return {}
    return dict(
        Order.objects.filter(menu_id__in=menu_ids, status=Order.Status.PLACED)
        .values("menu_id")
        .annotate(total=Coalesce(Sum("quantity"), 0))
        .values_list("menu_id", "total")
    )


def build_training_dataframe(min_prior_menus=MIN_PRIOR_MENUS):
    """Build per-(cook, date) training dataset with zero future leakage."""
    menus = list(DailyMenu.objects.select_related("cook").order_by("cook_id", "date"))
    if not menus:
        return pd.DataFrame(
            columns=["cook_id", "date", *FEATURE_COLUMNS, TARGET_COLUMN, "is_sold_out"]
        )

    placed_by_menu = _placed_boxes_by_menu([m.pk for m in menus])
    holiday_dates = set(Holiday.objects.values_list("date", flat=True))

    history_by_cook = defaultdict(dict)
    rows = []

    for menu in menus:
        cook_history = history_by_cook[menu.cook_id]
        lags = _compute_lag_features(cook_history, menu.date)
        boxes_sold = int(placed_by_menu.get(menu.pk, 0))
        is_sold_out = menu.boxes_left == 0

        if lags["prior_menu_count"] >= min_prior_menus and not np.isnan(lags["prev_7d_avg"]):
            rows.append(
                {
                    "cook_id": menu.cook_id,
                    "date": menu.date,
                    "weekday": menu.date.weekday(),
                    "dish_name": menu.dish_name,
                    "price": float(menu.price),
                    "holiday_flag": 1 if menu.date in holiday_dates else 0,
                    "same_weekday_last_week": lags["same_weekday_last_week"],
                    "prev_7d_avg": lags["prev_7d_avg"],
                    TARGET_COLUMN: boxes_sold,
                    "is_sold_out": is_sold_out,
                }
            )

        # Record today's menu only AFTER computing features for today (no leakage)
        cook_history[menu.date] = {
            "boxes_sold": boxes_sold,
            "is_sold_out": is_sold_out,
        }

    return pd.DataFrame(rows)


def build_features_for_cook_date(cook, target_date, dish_name, price, min_prior_menus=MIN_PRIOR_MENUS):
    """Build single-row features for tomorrow's forecast using only dates < target_date."""
    prior_menus = list(
        DailyMenu.objects.filter(cook=cook, date__lt=target_date).order_by("date")
    )
    placed_by_menu = _placed_boxes_by_menu([m.pk for m in prior_menus])

    history_by_date = {}
    seen_dishes = set()
    total_sold_out = 0
    for menu in prior_menus:
        sold = int(placed_by_menu.get(menu.pk, 0))
        sold_out = menu.boxes_left == 0
        if sold_out:
            total_sold_out += 1
        seen_dishes.add(menu.dish_name.strip().lower())
        history_by_date[menu.date] = {
            "boxes_sold": sold,
            "is_sold_out": sold_out,
        }

    lags = _compute_lag_features(history_by_date, target_date)
    has_enough_data = (
        lags["prior_menu_count"] >= min_prior_menus
        and not np.isnan(lags["prev_7d_avg"])
    )
    is_holiday = Holiday.objects.filter(date=target_date).exists()
    is_new_dish = dish_name.strip().lower() not in seen_dishes

    features_df = pd.DataFrame(
        [
            {
                "weekday": target_date.weekday(),
                "dish_name": dish_name.strip(),
                "price": float(price),
                "holiday_flag": 1 if is_holiday else 0,
                "same_weekday_last_week": lags["same_weekday_last_week"],
                "prev_7d_avg": lags["prev_7d_avg"],
            }
        ]
    )

    return {
        "features_df": features_df,
        "has_enough_data": has_enough_data,
        "is_new_dish": is_new_dish,
        "is_holiday": is_holiday,
        "prior_menu_count": lags["prior_menu_count"],
        "recent_7d_count": lags["recent_7d_count"],
        "recent_sold_out_count": lags["recent_sold_out_count"],
        "total_sold_out_count": total_sold_out,
    }
