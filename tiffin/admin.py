from django.contrib import admin

from .models import DailyMenu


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
