import joblib

from .features import build_features_for_cook_date
from .modeling import MODEL_PATH


def load_model_artifact(model_path=None):
    """Load the saved joblib model bundle from disk (never trains in web requests)."""
    path = model_path or MODEL_PATH
    if not path.exists():
        return None
    return joblib.load(path)


def predict_demand_for_cook(cook, target_date, dish_name, price, model_path=None):
    """Compute tomorrow's forecast for a cook using only history prior to target_date."""
    context = build_features_for_cook_date(
        cook=cook,
        target_date=target_date,
        dish_name=dish_name,
        price=price,
    )
    row = context["features_df"].iloc[0]

    base_info = {
        "target_date": target_date,
        "dish_name": dish_name.strip(),
        "price": price,
        "is_new_dish": context["is_new_dish"],
        "is_holiday": context["is_holiday"],
        "prior_menu_count": context["prior_menu_count"],
        "recent_7d_count": context["recent_7d_count"],
        "recent_sold_out_count": context["recent_sold_out_count"],
        "total_sold_out_count": context["total_sold_out_count"],
        "same_weekday_last_week": (
            None
            if row["same_weekday_last_week"] != row["same_weekday_last_week"]
            else round(float(row["same_weekday_last_week"]), 1)
        ),
        "prev_7d_avg": (
            None
            if row["prev_7d_avg"] != row["prev_7d_avg"]
            else round(float(row["prev_7d_avg"]), 1)
        ),
    }

    if not context["has_enough_data"]:
        return {
            **base_info,
            "status": "insufficient_data",
            "message": "Not enough data yet",
        }

    artifact = load_model_artifact(model_path=model_path)
    if artifact is None:
        return {
            **base_info,
            "status": "model_missing",
            "message": "Forecast model is not trained yet. Run manage.py train_forecast_model.",
        }

    raw_prediction = float(artifact["model"].predict(context["features_df"])[0])
    predicted_exact = max(0.0, raw_prediction)
    predicted_boxes = max(0, round(predicted_exact))

    return {
        **base_info,
        "status": "ok",
        "predicted_boxes": predicted_boxes,
        "predicted_exact": round(predicted_exact, 1),
        "model_name": artifact.get("model_name", "Saved Model"),
        "final_test_mae": artifact.get("final_test_mae"),
    }
