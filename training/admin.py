from django.contrib import admin

from .models import LiftLog, PlanExercise, TrainerAssignment, TrainerProfile, WeightLog, WorkoutPlan


@admin.register(TrainerProfile)
class TrainerProfileAdmin(admin.ModelAdmin):
    list_display = ["user", "specialty"]
    search_fields = ["user__email", "user__first_name", "user__last_name", "specialty"]


@admin.register(TrainerAssignment)
class TrainerAssignmentAdmin(admin.ModelAdmin):
    list_display = ["member", "trainer", "assigned_at"]
    search_fields = ["member__email", "trainer__email"]


class PlanExerciseInline(admin.TabularInline):
    model = PlanExercise
    extra = 0


@admin.register(WorkoutPlan)
class WorkoutPlanAdmin(admin.ModelAdmin):
    list_display = ["title", "member", "trainer", "created_at"]
    search_fields = ["title", "member__email", "trainer__email"]
    inlines = [PlanExerciseInline]


@admin.register(WeightLog)
class WeightLogAdmin(admin.ModelAdmin):
    list_display = ["member", "weight_kg", "date"]
    search_fields = ["member__email"]


@admin.register(LiftLog)
class LiftLogAdmin(admin.ModelAdmin):
    list_display = ["member", "exercise", "weight_kg", "date"]
    search_fields = ["member__email", "exercise"]
