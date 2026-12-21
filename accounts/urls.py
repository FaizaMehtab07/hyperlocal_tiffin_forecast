from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("", views.home_view, name="home"),
    path("accounts/register/", views.register_view, name="register"),
    path("accounts/login/", views.CustomLoginView.as_view(), name="login"),
    path("accounts/logout/", views.CustomLogoutView.as_view(), name="logout"),
    path("cook/", views.cook_home_view, name="cook_home"),
    path("customer/", views.customer_home_view, name="customer_home"),
]
