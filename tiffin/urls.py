from django.urls import path

from . import views

app_name = "tiffin"

urlpatterns = [
    path("cook/", views.cook_dashboard_view, name="cook_dashboard"),
    path("cook/menus/new/", views.menu_create_view, name="menu_create"),
    path("cook/menus/<int:pk>/edit/", views.menu_edit_view, name="menu_edit"),
    path("cook/orders/", views.cook_orders_view, name="cook_orders"),
    path("menus/", views.customer_menus_view, name="customer_menus"),
    path("menus/<int:menu_id>/order/", views.order_create_view, name="order_create"),
    path("orders/", views.my_orders_view, name="my_orders"),
    path("orders/<int:pk>/cancel/", views.order_cancel_view, name="order_cancel"),
]
