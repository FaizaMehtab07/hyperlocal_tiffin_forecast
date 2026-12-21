from django.urls import path

from . import views

app_name = "tiffin"

urlpatterns = [
    path("cook/", views.cook_dashboard_view, name="cook_dashboard"),
    path("cook/menus/new/", views.menu_create_view, name="menu_create"),
    path("cook/menus/<int:pk>/edit/", views.menu_edit_view, name="menu_edit"),
    path("menus/", views.customer_menus_view, name="customer_menus"),
]
