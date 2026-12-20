from django.db import models
from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.conf import settings
from django.utils import timezone


# Create your models here.
class UserManager(BaseUserManager):
    """Creates users with an email instead of a username."""

    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("Users must have an email address")
        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)  # hashes the password
        user.save()
        return user

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("role", User.Role.ADMIN)
        return self.create_user(email, password, **extra_fields)


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = "ADMIN", "Admin"
        TRAINER = "TRAINER", "Trainer"
        MEMBER = "MEMBER", "Member"
        RECEPTIONIST = "RECEPTIONIST", "Receptionist"

    username = None  # we log in with email instead
    email = models.EmailField(
        unique=True,
        error_messages={"unique": "An account with this email already exists."},
    )
    phone = models.CharField(max_length=20)
    photo = models.ImageField(upload_to="profiles/", blank=True)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.MEMBER)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    objects = UserManager()

    def __str__(self):
        return self.email


class TodoItem(models.Model):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="todo_items",
    )
    title = models.CharField(max_length=120)
    date = models.DateField()
    is_done = models.BooleanField(default=False)

    class Meta:
        ordering = ["is_done", "date", "id"]

    @property
    def is_overdue(self):
        return not self.is_done and self.date < timezone.localdate()