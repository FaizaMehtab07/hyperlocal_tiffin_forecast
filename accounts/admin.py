from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    """Expose role, phone, and pincode in Django Admin."""

    list_display = ("username", "role", "pincode", "phone", "is_staff", "is_active")
    list_filter = ("role", "is_staff", "is_active", "pincode")
    search_fields = ("username", "phone", "pincode", "email")

    fieldsets = UserAdmin.fieldsets + (
        ("Tiffin Profile", {"fields": ("role", "phone", "pincode")}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("Tiffin Profile", {"fields": ("role", "phone", "pincode")}),
    )
