from django.urls import path

from . import views

app_name = "forecasting"

urlpatterns = [
    path("cook/forecast/", views.forecast_view, name="forecast"),
]
