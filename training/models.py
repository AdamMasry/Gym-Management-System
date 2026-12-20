from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from accounts.models import User
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db.models.functions import Lower
from django.templatetags.static import static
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

    from_waitlist = models.BooleanField(default=False)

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


class WaitlistEntry(models.Model):
    member = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="waitlist_entries",
        limit_choices_to={"role": User.Role.MEMBER},
    )
    gym_class = models.ForeignKey(
        GymClass,
        on_delete=models.CASCADE,
        related_name="waitlist_entries",
    )
    class_date = models.DateField()
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        # First come, first served. The id decides when two times are equal.
        ordering = ["joined_at", "id"]
        verbose_name_plural = "waitlist entries"
        constraints = [
            models.UniqueConstraint(
                fields=["member", "gym_class", "class_date"],
                name="unique_member_class_waitlist",
            )
        ]

    @property
    def place(self):
        """The place in line, starting at 1."""
        is_ahead = models.Q(joined_at__lt=self.joined_at) | models.Q(
            joined_at=self.joined_at, pk__lt=self.pk
        )
        ahead = WaitlistEntry.objects.filter(
            is_ahead, gym_class=self.gym_class_id, class_date=self.class_date
        )
        return ahead.count() + 1

    def __str__(self):
        return f"{self.member} waits for {self.gym_class.name} ({self.class_date})"


def not_in_future(value):
    if value > timezone.localdate():
        raise ValidationError("The date can't be in the future.")


class Exercise(models.Model):
    class Muscle(models.TextChoices):
        ABDOMINALS = "abdominals", "Abdominals"
        ABDUCTORS = "abductors", "Abductors"
        ADDUCTORS = "adductors", "Adductors"
        BICEPS = "biceps", "Biceps"
        CALVES = "calves", "Calves"
        CHEST = "chest", "Chest"
        FOREARMS = "forearms", "Forearms"
        GLUTES = "glutes", "Glutes"
        HAMSTRINGS = "hamstrings", "Hamstrings"
        LATS = "lats", "Lats"
        LOWER_BACK = "lower back", "Lower Back"
        MIDDLE_BACK = "middle back", "Middle Back"
        NECK = "neck", "Neck"
        QUADRICEPS = "quadriceps", "Quadriceps"
        SHOULDERS = "shoulders", "Shoulders"
        TRAPS = "traps", "Traps"
        TRICEPS = "triceps", "Triceps"

    class Equipment(models.TextChoices):
        BODY_ONLY = "body only", "Body Only"
        BARBELL = "barbell", "Barbell"
        DUMBBELL = "dumbbell", "Dumbbell"
        MACHINE = "machine", "Machine"

    class Level(models.TextChoices):
        BEGINNER = "beginner", "Beginner"
        INTERMEDIATE = "intermediate", "Intermediate"
        EXPERT = "expert", "Expert"

    # The id in Free Exercise DB. Empty for exercises an admin added.
    source_id = models.CharField(max_length=100, unique=True, null=True, blank=True, editable=False)
    name = models.CharField(max_length=100)
    muscle_group = models.CharField(max_length=20, choices=Muscle.choices)
    secondary_muscles = models.JSONField(default=list, blank=True, editable=False)
    equipment = models.CharField(max_length=20, choices=Equipment.choices)
    level = models.CharField(max_length=20, choices=Level.choices)
    steps = models.TextField(blank=True)
    is_visible = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                Lower("name"),
                name="unique_exercise_name",
                violation_error_message="An exercise with this name already exists.",
            )
        ]

    @property
    def step_list(self):
        return [step.strip() for step in self.steps.splitlines() if step.strip()]

    @property
    def also_works(self):
        return ", ".join(muscle.title() for muscle in self.secondary_muscles)

    @property
    def cover(self):
        images = list(self.images.all())
        return images[0] if images else None

    def __str__(self):
        return self.name


class ExerciseImage(models.Model):
    exercise = models.ForeignKey(Exercise, on_delete=models.CASCADE, related_name="images")
    # Dataset images are static files. Images an admin adds are uploads.
    static_path = models.CharField(max_length=200, blank=True)
    upload = models.ImageField(upload_to="exercises/", blank=True)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]

    @property
    def url(self):
        return self.upload.url if self.upload else static(self.static_path)

    def __str__(self):
        return f"{self.exercise}: image {self.order + 1}"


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
    created_at = models.DateTimeField(auto_now_add=True)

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
    library_exercise = models.ForeignKey(
        Exercise,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="lift_logs",
    )
    weight_kg = models.DecimalField(
        max_digits=5,
        decimal_places=1,
        validators=[MinValueValidator(Decimal("0.5")), MaxValueValidator(Decimal("700"))],
    )
    date = models.DateField(default=timezone.localdate, validators=[not_in_future])
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]

    @property
    def display_name(self):
        return self.library_exercise.name if self.library_exercise else self.exercise

    def __str__(self):
        return f"{self.member}: {self.exercise} {self.weight_kg} kg on {self.date}"


class Message(models.Model):
    # A conversation is always between one member and the trainer assigned to them.
    member = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="trainer_messages",
        limit_choices_to={"role": User.Role.MEMBER},
    )
    trainer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="member_messages",
        limit_choices_to={"role": User.Role.TRAINER},
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="sent_messages",
    )
    body = models.TextField(max_length=1000)
    sent_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["sent_at", "id"]

    def __str__(self):
        return f"{self.sender} -> {self.member if self.sender_id == self.trainer_id else self.trainer}"


class Badge(models.Model):
    member = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="badges",
        limit_choices_to={"role": User.Role.MEMBER},
    )
    code = models.CharField(max_length=30)
    earned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["earned_at", "id"]
        constraints = [
            models.UniqueConstraint(fields=["member", "code"], name="unique_member_badge"),
        ]

    def __str__(self):
        return f"{self.member}: {self.code}"
