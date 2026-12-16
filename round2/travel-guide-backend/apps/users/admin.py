from django.contrib import admin

from .models import OTPCode, User


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ("email", "name", "subscription_status", "is_staff", "created_at")
    search_fields = ("email", "name")


@admin.register(OTPCode)
class OTPCodeAdmin(admin.ModelAdmin):
    list_display = ("email", "expires_at", "attempts", "used_at", "created_at")
    search_fields = ("email",)
