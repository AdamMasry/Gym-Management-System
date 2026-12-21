from django.contrib import admin

from .models import EmailLog, WinbackMessage


@admin.register(WinbackMessage)
class WinbackMessageAdmin(admin.ModelAdmin):
    list_display = ("subject", "kind", "is_active", "order")
    list_filter = ("kind", "is_active")


@admin.register(EmailLog)
class EmailLogAdmin(admin.ModelAdmin):
    list_display = ("sent_at", "to_email", "kind", "subject", "status")
    list_filter = ("kind", "status")
    search_fields = ("to_email", "subject")
    readonly_fields = [field.name for field in EmailLog._meta.fields]