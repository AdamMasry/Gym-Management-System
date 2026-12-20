from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from accounts.models import User
from training.models import not_in_future

from . import calculations
from .calculations import Activity, Goal, Sex


def between(low, high, message):
    return [MinValueValidator(Decimal(low), message), MaxValueValidator(Decimal(high), message)]


WEIGHT_LIMITS = between(20, 300, "Weight must be between 20 and 300 kg.")


class HealthResult(models.Model):
    member = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="health_results",
        limit_choices_to={"role": User.Role.MEMBER},
    )
    sex = models.CharField(max_length=10, choices=Sex.choices)
    age = models.PositiveSmallIntegerField(validators=between(10, 100, "Age must be between 10 and 100."))
    height_cm = models.DecimalField(
        "height (cm)",
        max_digits=5,
        decimal_places=1,
        validators=between(100, 250, "Height must be between 100 and 250 cm."),
    )
    weight_kg = models.DecimalField("weight (kg)", max_digits=5, decimal_places=1, validators=WEIGHT_LIMITS)
    activity = models.CharField(max_length=10, choices=Activity.choices)
    goal = models.CharField(max_length=15, choices=Goal.choices)

    bmi = models.DecimalField(max_digits=4, decimal_places=1)
    bmr = models.PositiveIntegerField()
    maintenance = models.PositiveIntegerField()
    # Empty for members under 18 who want to lose fat.
    target = models.PositiveIntegerField(null=True, blank=True)
    protein_g = models.PositiveIntegerField()
    water_l = models.DecimalField(max_digits=4, decimal_places=1)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def calculate(self):
        numbers = calculations.calculate(
            sex=self.sex,
            age=self.age,
            height_cm=self.height_cm,
            weight_kg=self.weight_kg,
            activity=self.activity,
            goal=self.goal,
        )
        for name, value in numbers.items():
            setattr(self, name, value)

    @property
    def bmi_category(self):
        # The categories are for adults only.
        return calculations.bmi_category(self.bmi) if self.age >= calculations.ADULT_AGE else ""

    @property
    def bmi_position(self):
        # The scale on the page runs from 15 to 35.
        return min(max(float(self.bmi - 15) * 5, 0), 100)

    @property
    def target_note(self):
        change = calculations.GOAL_CHANGES[self.goal]
        if self.target != self.maintenance + change:
            return "Raised to the safe minimum"
        if change == 0:
            return "Same as maintenance"
        return f"{abs(change)} {'over' if change > 0 else 'under'} maintenance"

    @property
    def target_percent(self):
        return min(round(self.target * 100 / self.maintenance), 100)

    def __str__(self):
        return f"{self.member}: BMI {self.bmi} on {timezone.localdate(self.created_at)}"


class WeightEntry(models.Model):
    member = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="health_weights",
        limit_choices_to={"role": User.Role.MEMBER},
    )
    weight_kg = models.DecimalField("weight (kg)", max_digits=5, decimal_places=1, validators=WEIGHT_LIMITS)
    date = models.DateField(default=timezone.localdate, validators=[not_in_future])

    class Meta:
        ordering = ["-date"]
        verbose_name_plural = "weight entries"
        constraints = [
            models.UniqueConstraint(fields=["member", "date"], name="one_health_weight_per_day"),
        ]

    def __str__(self):
        return f"{self.member}: {self.weight_kg} kg on {self.date}"


class TargetWeight(models.Model):
    member = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="health_target",
        limit_choices_to={"role": User.Role.MEMBER},
    )
    target_kg = models.DecimalField(
        "target weight (kg)", max_digits=5, decimal_places=1, validators=WEIGHT_LIMITS
    )

    def __str__(self):
        return f"{self.member}: target {self.target_kg} kg"
