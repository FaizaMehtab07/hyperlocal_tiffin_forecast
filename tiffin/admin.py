from django.contrib import admin

from .models import DailyMenu, Holiday, Order


@admin.register(DailyMenu)
class DailyMenuAdmin(admin.ModelAdmin):
    list_display = (
        "date",
        "dish_name",
        "cook",
        "price",
        "boxes_left",
        "box_limit",
        "cutoff_at",
        "is_sample",
    )
    list_filter = ("date", "is_sample", "cook__pincode")
    search_fields = ("dish_name", "cook__username", "cook__pincode")
    ordering = ("-date", "cook__username")


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "menu",
        "customer",
        "quantity",
        "status",
        "created_at",
        "cancelled_at",
        "is_sample",
    )
    list_filter = ("status", "is_sample", "menu__date")
    search_fields = ("customer__username", "menu__dish_name", "menu__cook__username")
    ordering = ("-created_at",)


@admin.register(Holiday)
class HolidayAdmin(admin.ModelAdmin):
    list_display = ("date", "name", "is_sample")
    list_filter = ("is_sample",)
    search_fields = ("name",)
    ordering = ("date",)
