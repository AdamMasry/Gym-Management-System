from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from accounts.models import User
from django.core.validators import MaxValueValidator, MinValueValidator
from django.utils import timezone

class TrainerProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="trainer_profile",
        limit_choices_to={"role": User.Role.TRAINER},
    )
    specialty = models.CharField(max_length=100)
    bio = models.TextField(blank=True)

    def __str__(self):
        return f"{self.user.get_full_name() or self.user.email} ({self.specialty})"


class TrainerAssignment(models.Model):
    member = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="trainer_assignment",
        limit_choices_to={"role": User.Role.MEMBER},
    )
    trainer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="assigned_members",
        limit_choices_to={"role": User.Role.TRAINER},
    )
    assigned_at = models.DateTimeField(auto_now=True)

    def clean(self):
        if self.trainer.role != User.Role.TRAINER:
            raise ValidationError({"trainer": "This user is not a trainer."})
        if self.member.role != User.Role.MEMBER:
            raise ValidationError({"member": "Only members can be assigned a trainer."})

    def __str__(self):
        return f"{self.member} -> {self.trainer}"

class GymClass(models.Model):
    class Day(models.TextChoices):
        MONDAY = "MON", "Monday"
        TUESDAY = "TUE", "Tuesday"
        WEDNESDAY = "WED", "Wednesday"
        THURSDAY = "THU", "Thursday"
        FRIDAY = "FRI", "Friday"
        SATURDAY = "SAT", "Saturday"
        SUNDAY = "SUN", "Sunday"

    trainer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="gym_classes",
        limit_choices_to={"role": User.Role.TRAINER},
    )

    name = models.CharField(max_length=100)

    day = models.CharField(
        max_length=3,
        choices=Day.choices,
    )

    class_time = models.TimeField()

    duration_minutes = models.PositiveIntegerField(
        validators=[MinValueValidator(1)],
    )

    capacity = models.PositiveIntegerField(
        validators=[
            MinValueValidator(
                1,
                message="Capacity must be greater than zero.",
            )
        ],
    )

    class Meta:
        ordering = ["day", "class_time", "name"]

    def clean(self):
        super().clean()

        if self.trainer_id and self.trainer.role != User.Role.TRAINER:
            raise ValidationError(
                {"trainer": "Only trainers can create classes."}
            )

    def __str__(self):
        return f"{self.name} - {self.get_day_display()}"


class WorkoutPlan(models.Model):
    member = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="workout_plans",
        limit_choices_to={"role": User.Role.MEMBER},
    )
    trainer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="written_plans",
        limit_choices_to={"role": User.Role.TRAINER},
    )
    title = models.CharField(max_length=100)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.title} ({self.member})"


class PlanExercise(models.Model):
    plan = models.ForeignKey(WorkoutPlan, on_delete=models.CASCADE, related_name="exercises")
    name = models.CharField(max_length=100)
    day = models.CharField(max_length=3, choices=GymClass.Day.choices)
    sets = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    reps = models.PositiveIntegerField(validators=[MinValueValidator(1)])

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.name}: {self.sets} x {self.reps}"

class Booking(models.Model):
    class Status(models.TextChoices):
        BOOKED = "BOOKED", "Booked"
        CANCELLED = "CANCELLED", "Cancelled"

    member = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="class_bookings",
        limit_choices_to={"role": User.Role.MEMBER},
    )

    gym_class = models.ForeignKey(
        GymClass,
        on_delete=models.CASCADE,
        related_name="bookings",
    )

    class_date = models.DateField()

    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.BOOKED,
    )

    booked_at = models.DateTimeField(auto_now_add=True)

    cancelled_at = models.DateTimeField(
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["class_date"]
        constraints = [
            models.UniqueConstraint(
                fields=["member", "gym_class", "class_date"],
                name="unique_member_class_booking",
            )
        ]

    def __str__(self):
        return (
            f"{self.member} - {self.gym_class.name} "
            f"({self.class_date})"
        )


def not_in_future(value):
    if value > timezone.localdate():
        raise ValidationError("The date can't be in the future.")


class WeightLog(models.Model):
    member = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="weight_logs",
        limit_choices_to={"role": User.Role.MEMBER},
    )
    weight_kg = models.DecimalField(
        max_digits=5,
        decimal_places=1,
        validators=[MinValueValidator(Decimal("20")), MaxValueValidator(Decimal("400"))],
    )
    date = models.DateField(default=timezone.localdate, validators=[not_in_future])

    class Meta:
        ordering = ["-date", "-id"]

    def __str__(self):
        return f"{self.member}: {self.weight_kg} kg on {self.date}"


class LiftLog(models.Model):
    member = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="lift_logs",
        limit_choices_to={"role": User.Role.MEMBER},
    )
    exercise = models.CharField(max_length=100)
    weight_kg = models.DecimalField(
        max_digits=5,
        decimal_places=1,
        validators=[MinValueValidator(Decimal("0.5")), MaxValueValidator(Decimal("700"))],
    )
    date = models.DateField(default=timezone.localdate, validators=[not_in_future])

    class Meta:
        ordering = ["-date", "-id"]

    def __str__(self):
        return f"{self.member}: {self.exercise} {self.weight_kg} kg on {self.date}"
