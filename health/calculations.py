"""The formulas behind the health calculator. Nothing here touches the database."""

from decimal import ROUND_HALF_UP, Decimal

from django.db import models


class Sex(models.TextChoices):
    MAN = "MAN", "Man"
    WOMAN = "WOMAN", "Woman"


class Activity(models.TextChoices):
    SITTING = "SITTING", "Sits all day"
    LIGHT = "LIGHT", "Light"
    MODERATE = "MODERATE", "Moderate"
    HARD = "HARD", "Hard"
    VERY_HARD = "VERY_HARD", "Very hard"


class Goal(models.TextChoices):
    LOSE_FAT = "LOSE_FAT", "Lose fat"
    MAINTAIN = "MAINTAIN", "Maintain"
    BUILD_MUSCLE = "BUILD_MUSCLE", "Build muscle"


ACTIVITY_FACTORS = {
    Activity.SITTING: Decimal("1.2"),
    Activity.LIGHT: Decimal("1.375"),
    Activity.MODERATE: Decimal("1.55"),
    Activity.HARD: Decimal("1.725"),
    Activity.VERY_HARD: Decimal("1.9"),
}
GOAL_CHANGES = {Goal.LOSE_FAT: -500, Goal.MAINTAIN: 0, Goal.BUILD_MUSCLE: 300}
MINIMUM_CALORIES = {Sex.MAN: 1500, Sex.WOMAN: 1200}
ADULT_AGE = 18


def round_to(value, step="1"):
    # Python's round() turns 2.5 into 2, so halves are rounded up here.
    return Decimal(value).quantize(Decimal(step), rounding=ROUND_HALF_UP)


def bmi(weight_kg, height_cm):
    height_m = Decimal(height_cm) / 100
    return round_to(Decimal(weight_kg) / (height_m * height_m), "0.1")


def bmi_category(value):
    if value < Decimal("18.5"):
        return "Underweight"
    if value < 25:
        return "Normal"
    if value < 30:
        return "Overweight"
    return "Obese"


def bmr(sex, age, height_cm, weight_kg):
    base = 10 * Decimal(weight_kg) + Decimal("6.25") * Decimal(height_cm) - 5 * age
    return base + (5 if sex == Sex.MAN else -161)


def target_calories(sex, age, goal, maintenance):
    """Returns None for members under 18 who want to lose fat."""
    if age < ADULT_AGE and goal == Goal.LOSE_FAT:
        return None
    return max(maintenance + GOAL_CHANGES[goal], MINIMUM_CALORIES[sex])


def calculate(*, sex, age, height_cm, weight_kg, activity, goal):
    resting = bmr(sex, age, height_cm, weight_kg)
    maintenance = int(round_to(resting * ACTIVITY_FACTORS[activity]))
    return {
        "bmi": bmi(weight_kg, height_cm),
        "bmr": int(round_to(resting)),
        "maintenance": maintenance,
        "target": target_calories(sex, age, goal, maintenance),
        "protein_g": int(round_to(Decimal(weight_kg) * Decimal("1.8"))),
        "water_l": round_to(Decimal(weight_kg) * Decimal("0.035"), "0.1"),
    }
