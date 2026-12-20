from django.contrib import admin

from .models import (
    CheckIn,
    Membership,
    MembershipPause,
    MembershipPlan,
    Payment,
    PromoCode,
)


@admin.register(MembershipPlan)
class MembershipPlanAdmin(admin.ModelAdmin):
    list_display = ["name", "duration_days", "price", "is_active"]
    list_filter = ["is_active"]
    search_fields = ["name"]


@admin.register(Membership)
class MembershipAdmin(admin.ModelAdmin):
    list_display = [
        "member",
        "plan",
        "start_date",
        "end_date",
        "status_label",
    ]
    list_filter = ["plan"]
    search_fields = [
        "member__email",
        "member__first_name",
        "member__last_name",
    ]


@admin.register(MembershipPause)
class MembershipPauseAdmin(admin.ModelAdmin):
    list_display = ["membership", "start_date", "end_date"]
    list_filter = ["start_date", "end_date"]


@admin.register(PromoCode)
class PromoCodeAdmin(admin.ModelAdmin):
    list_display = [
        "code",
        "discount_type",
        "discount_value",
        "expiry_date",
        "used_count",
        "max_uses",
        "is_active",
    ]
    list_filter = ["discount_type", "is_active", "expiry_date"]
    search_fields = ["code"]
    readonly_fields = ["used_count", "created_at"]
    ordering = ["-created_at"]


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = [
        "invoice_number",
        "member",
        "plan",
        "amount",
        "discount_amount",
        "promo_code",
        "payment_method",
        "payment_date",
        "status",
    ]
    list_filter = ["status", "payment_method", "payment_date", "plan"]
    search_fields = [
        "invoice_number",
        "member__email",
        "member__first_name",
        "member__last_name",
        "promo_code__code",
    ]
    readonly_fields = [
        "invoice_number",
        "payment_date",
        "status",
        "provider_reference",
        "review_note",
    ]
    ordering = ["-payment_date"]


@admin.register(CheckIn)
class CheckInAdmin(admin.ModelAdmin):
    list_display = ["member", "checked_at", "recorded_by"]
    list_filter = ["checked_at"]
    search_fields = [
        "member__email",
        "member__first_name",
        "member__last_name",
    ]
    ordering = ["-checked_at"]
