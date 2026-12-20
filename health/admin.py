from django.contrib import admin

from .models import HealthResult, TargetWeight, WeightEntry


@admin.register(HealthResult)
class HealthResultAdmin(admin.ModelAdmin):
    list_display = ["member", "goal", "bmi", "target", "created_at"]
    search_fields = ["member__email"]


@admin.register(WeightEntry)
class WeightEntryAdmin(admin.ModelAdmin):
    list_display = ["member", "weight_kg", "date"]
    search_fields = ["member__email"]


@admin.register(TargetWeight)
class TargetWeightAdmin(admin.ModelAdmin):
    list_display = ["member", "target_kg"]
    search_fields = ["member__email"]
