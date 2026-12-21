from django.conf import settings
from django.db import models
from django.utils import timezone


class WinbackMessage(models.Model):
    """A text the win-back run can send. Admins edit these on the Win-back Messages page."""

    class Kind(models.TextChoices):
        MOTIVATIONAL = "MOTIVATIONAL", "Motivational, no code"
        RENEWAL = "RENEWAL", "Renewal, with 10% code"

    kind = models.CharField(max_length=12, choices=Kind.choices)
    subject = models.CharField(max_length=120)
    body = models.TextField(
        help_text=(
            "Placeholders: {first_name} {days_quiet} {plan} {ended_on} "
            "{code} {code_expires}. {code} and {code_expires} only work "
            "in renewal messages."
        ),
    )
    is_active = models.BooleanField(default=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return f"{self.get_kind_display()}: {self.subject}"


class EmailLog(models.Model):
    """One row for every email Nabd tries to send."""

    class Kind(models.TextChoices):
        BOOKING = "BOOKING", "Booking"
        MEMBERSHIP = "MEMBERSHIP", "Membership"
        INVOICE = "INVOICE", "Invoice"
        MOTIVATIONAL = "MOTIVATIONAL", "Win-back"
        RENEWAL = "RENEWAL", "Renewal code"

    class Status(models.TextChoices):
        SENT = "SENT", "Sent"
        FAILED = "FAILED", "Failed"

    member = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="email_logs",
    )
    to_email = models.EmailField()
    kind = models.CharField(max_length=12, choices=Kind.choices)
    subject = models.CharField(max_length=200)
    attachment = models.CharField(max_length=100, blank=True, default="")
    status = models.CharField(max_length=6, choices=Status.choices)
    error = models.CharField(max_length=200, blank=True, default="")
    message = models.ForeignKey(
        WinbackMessage,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sends",
    )
    promo_code = models.ForeignKey(
        "memberships.PromoCode",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="email_logs",
    )
    sent_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-sent_at", "-id"]

    def __str__(self):
        return f"{self.get_kind_display()} to {self.to_email} ({self.status})"