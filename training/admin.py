from django.contrib import admin

from .models import (
    Badge,
    Exercise,
    ExerciseImage,
    LiftLog,
    PlanExercise,
    TrainerAssignment,
    TrainerProfile,
    WaitlistEntry,
    WeightLog,
    WorkoutPlan,
)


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


class ExerciseImageInline(admin.TabularInline):
    model = ExerciseImage
    extra = 0


@admin.register(Exercise)
class ExerciseAdmin(admin.ModelAdmin):
    list_display = ["name", "muscle_group", "equipment", "level", "is_visible"]
    list_filter = ["is_visible", "equipment", "muscle_group"]
    search_fields = ["name"]
    inlines = [ExerciseImageInline]


@admin.register(WeightLog)
class WeightLogAdmin(admin.ModelAdmin):
    list_display = ["member", "weight_kg", "date", "created_at"]
    search_fields = ["member__email"]


@admin.register(LiftLog)
class LiftLogAdmin(admin.ModelAdmin):
    list_display = ["member", "exercise", "library_exercise", "weight_kg", "date", "created_at"]
    search_fields = ["member__email", "exercise"]
    autocomplete_fields = ["library_exercise"]


@admin.register(WaitlistEntry)
class WaitlistEntryAdmin(admin.ModelAdmin):
    list_display = ["gym_class", "class_date", "member", "joined_at"]
    list_filter = ["class_date"]
    search_fields = ["member__email", "gym_class__name"]


@admin.register(Badge)
class BadgeAdmin(admin.ModelAdmin):
    list_display = ["member", "code", "earned_at"]
    list_filter = ["code"]
    search_fields = ["member__email"]
