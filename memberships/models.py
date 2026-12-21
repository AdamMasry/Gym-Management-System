
import uuid
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models, transaction
from django.utils import timezone

from accounts.models import User


def generate_invoice_number():
    return uuid.uuid4().hex.upper()


class MembershipPlan(models.Model):
    name = models.CharField(max_length=100, unique=True)

    duration_days = models.PositiveIntegerField(
        validators=[MinValueValidator(1)]
    )

    price = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        validators=[
            MinValueValidator(
                Decimal("0.01"),
                message="Price must be greater than zero."
            )
        ],
    )

    is_active = models.BooleanField(
        default=True,
        help_text="Only active plans are shown to members.",
    )

    class Meta:
        ordering = ["price", "name"]

    def __str__(self):
        return f"{self.name} ({self.duration_days} days)"


class Membership(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        FROZEN = "FROZEN", "Frozen"
        EXPIRED = "EXPIRED", "Expired"

    class Action(models.TextChoices):
        SUBSCRIBE = "SUBSCRIBE", "Subscribe"
        RENEW = "RENEW", "Renew"
        FREEZE = "FREEZE", "Freeze"

    MAX_FREEZE_DAYS = 30

    member = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="membership",
        limit_choices_to={"role": User.Role.MEMBER},
    )

    plan = models.ForeignKey(
        MembershipPlan,
        on_delete=models.PROTECT,
        related_name="memberships",
    )

    start_date = models.DateField()
    end_date = models.DateField()
    frozen_until = models.DateField(null=True, blank=True)

    last_action = models.CharField(
        max_length=10,
        choices=Action.choices,
        default=Action.SUBSCRIBE,
    )

    class Meta:
        ordering = ["end_date"]

    @property
    def status(self):
        today = timezone.localdate()

        if today > self.end_date:
            return self.Status.EXPIRED

        if self.frozen_until and today < self.frozen_until:
            return self.Status.FROZEN

        return self.Status.ACTIVE

    @property
    def status_label(self):
        return self.Status(self.status).label

    @classmethod
    def subscribe(cls, member, plan):
        if not plan.is_active:
            raise ValidationError("This plan is not available.")

        membership = cls.objects.filter(member=member).first()

        if membership and membership.status != cls.Status.EXPIRED:
            raise ValidationError(
                "You already have a membership. Renew it instead."
            )

        if membership is None:
            membership = cls(member=member)

        today = timezone.localdate()
        old_end_date = None
        if membership.pk and membership.status == cls.Status.EXPIRED:
            old_end_date = membership.end_date

        membership.plan = plan
        membership.start_date = today
        membership.end_date = today + timedelta(days=plan.duration_days)
        membership.frozen_until = None
        membership.last_action = cls.Action.SUBSCRIBE

        membership.save()
        if old_end_date is not None:
            start = old_end_date + timedelta(days=1)
            end = today - timedelta(days=1)
            if start <= end:
                MembershipPause.objects.create(
                    membership=membership,
                    start_date=start,
                    end_date=end,
                )
        return membership

    def renew(self):
        status = self.status

        if (
            status == self.Status.FROZEN
            and self.last_action == self.Action.RENEW
        ):
            raise ValidationError(
                "This frozen membership was already renewed. "
                "Wait until the freeze ends."
            )

        duration = timedelta(days=self.plan.duration_days)

        if status == self.Status.EXPIRED:
            old_end_date = self.end_date
            self.start_date = timezone.localdate()
            self.end_date = self.start_date + duration
            self.frozen_until = None
        else:
            old_end_date = None
            self.end_date += duration

        self.last_action = self.Action.RENEW
        self.save()
        if old_end_date is not None:
            today = timezone.localdate()
            start = old_end_date + timedelta(days=1)
            end = today - timedelta(days=1)
            if start <= end:
                MembershipPause.objects.create(
                    membership=self,
                    start_date=start,
                    end_date=end,
                )

    @transaction.atomic
    def freeze(self, days):
        if self.status == self.Status.EXPIRED:
            raise ValidationError(
                "An expired membership cannot be frozen. Renew it first."
            )

        if self.status == self.Status.FROZEN:
            raise ValidationError("This membership is already frozen.")

        if days < 1 or days > self.MAX_FREEZE_DAYS:
            raise ValidationError(
                f"You can freeze for 1 to {self.MAX_FREEZE_DAYS} days."
            )

        self.frozen_until = timezone.localdate() + timedelta(days=days)
        self.end_date += timedelta(days=days)
        self.last_action = self.Action.FREEZE
        self.save()
        today = timezone.localdate()
        MembershipPause.objects.create(
            membership=self,
            start_date=today,
            end_date=self.frozen_until - timedelta(days=1),
        )
        transaction.on_commit(lambda: email_membership_change(self.pk, "FROZEN"))

    def __str__(self):
        return f"{self.member} - {self.plan.name} ({self.status_label})"


def email_membership_change(membership_pk, change):
    from notifications import emails

    membership = (
        Membership.objects.select_related("member", "plan")
        .filter(pk=membership_pk)
        .first()
    )
    if membership:
        emails.send_membership_change(membership, change)


class PromoCode(models.Model):
    class DiscountType(models.TextChoices):
        PERCENTAGE = "PERCENTAGE", "Percentage"
        FIXED = "FIXED", "Fixed Amount"

    class Source(models.TextChoices):
        ADMIN = "ADMIN", "Made by an admin"
        WINBACK = "WINBACK", "Win-back email"

    code = models.CharField(max_length=40, unique=True)

    discount_type = models.CharField(
        max_length=12,
        choices=DiscountType.choices,
    )

    discount_value = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )

    expiry_date = models.DateField()

    max_uses = models.PositiveIntegerField(
        validators=[MinValueValidator(1)]
    )

    used_count = models.PositiveIntegerField(default=0)

    is_active = models.BooleanField(default=True)

    member = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="promo_codes",
        limit_choices_to={"role": User.Role.MEMBER},
        help_text="Leave empty so every member can use the code.",
    )

    source = models.CharField(
        max_length=10,
        choices=Source.choices,
        default=Source.ADMIN,
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        self.code = self.code.strip().upper()
        super().save(*args, **kwargs)

    def clean(self):
        super().clean()

        if self.discount_type == self.DiscountType.PERCENTAGE:
            if self.discount_value > 100:
                raise ValidationError({
                    "discount_value": "Percentage cannot exceed 100%."
                })

        if self.max_uses and self.used_count > self.max_uses:
            raise ValidationError({
                "max_uses": "Maximum uses cannot be lower than current usage."
            })

        if self.member_id and self.member.role != User.Role.MEMBER:
            raise ValidationError({
                "member": "A promo code can only be limited to a member."
            })

    @property
    def is_expired(self):
        return timezone.localdate() > self.expiry_date

    @property
    def is_fully_used(self):
        return self.used_count >= self.max_uses

    def is_for(self, member):
        """True when this member may use the code."""
        if not self.member_id:
            return True
        return member is not None and member.pk == self.member_id

    def calculate_discount(self, price, member=None):
        if not self.is_for(member):
            raise ValidationError("This code is for another member.")

        if not self.is_active:
            raise ValidationError("This promo code is inactive.")

        if self.is_expired:
            raise ValidationError("This promo code has expired.")

        if self.is_fully_used:
            raise ValidationError(
                "This promo code has reached its usage limit."
            )

        price = Decimal(str(price))

        if price < 0:
            raise ValidationError("Price cannot be negative.")

        if self.discount_type == self.DiscountType.PERCENTAGE:
            discount = (
                price * self.discount_value / Decimal("100")
            )
        elif self.discount_type == self.DiscountType.FIXED:
            discount = self.discount_value
        else:
            raise ValidationError("Invalid discount type.")

        return min(
            discount,
            price,
        ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    def __str__(self):
        return self.code


class Payment(models.Model):
    class PaymentMethod(models.TextChoices):
        CASH = "CASH", "Cash"
        CARD = "CARD", "Credit/Debit Card"
        BANK_TRANSFER = "BANK_TRANSFER", "Bank Transfer"
        ONLINE = "ONLINE", "Online Payment"
        INSTAPAY = "INSTAPAY", "Instapay"
        EWALLET = "EWALLET", "E-Wallet"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        PAID = "PAID", "Paid"
        FAILED = "FAILED", "Failed"

    member = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="payments",
        limit_choices_to={"role": User.Role.MEMBER},
    )

    membership = models.ForeignKey(
        Membership,
        on_delete=models.PROTECT,
        related_name="payments",
        null=True,
        blank=True,
    )

    plan = models.ForeignKey(
        MembershipPlan,
        on_delete=models.PROTECT,
        related_name="payments",
    )

    amount = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )

    discount_amount = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
    )

    promo_code = models.ForeignKey(
        PromoCode,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="payments",
    )

    payment_method = models.CharField(
        max_length=20,
        choices=PaymentMethod.choices,
    )

    invoice_number = models.CharField(
        max_length=40,
        unique=True,
        default=generate_invoice_number,
        editable=False,
    )

    payment_date = models.DateTimeField(default=timezone.now)
    status = models.CharField(
        max_length=10,
        choices=Status.choices,
        default=Status.PAID,
    )
    provider_reference = models.CharField(
        max_length=64,
        blank=True,
        default="",
        db_index=True,
    )
    review_note = models.CharField(
        max_length=200,
        blank=True,
        default="",
    )

    class Meta:
        ordering = ["-payment_date"]

    @property
    def subtotal(self):
        return self.amount + self.discount_amount

    def clean(self):
        super().clean()

        if self.membership_id and self.member_id:
            if self.membership.member_id != self.member_id:
                raise ValidationError(
                    "This membership belongs to a different member."
                )

        if self.membership_id and self.plan_id:
            if self.membership.plan_id != self.plan_id:
                raise ValidationError(
                    "The plan must be the one this membership is on."
                )

        if self.plan_id:
            if self.discount_amount > self.plan.price:
                raise ValidationError(
                    "Discount cannot exceed the plan price."
                )

            expected_amount = self.plan.price - self.discount_amount

            if self.amount != expected_amount:
                raise ValidationError(
                    "Payment amount does not match the discounted plan price."
                )

            if self.promo_code_id and self.discount_amount <= 0:
                raise ValidationError(
                    "A promo code payment must include a discount."
                )

            if not self.promo_code_id and self.discount_amount > 0:
                raise ValidationError(
                    "A discount requires a promo code."
                )

    def __str__(self):
        return f"Invoice {self.invoice_number} - {self.member}"


class CheckIn(models.Model):
    member = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="check_ins",
        limit_choices_to={"role": User.Role.MEMBER},
    )

    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recorded_check_ins",
    )

    checked_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-checked_at"]

    def __str__(self):
        local = timezone.localtime(self.checked_at)
        return f"{self.member} at {local:%Y-%m-%d %H:%M}"


class MembershipPause(models.Model):
    membership = models.ForeignKey(
        Membership,
        on_delete=models.CASCADE,
        related_name="pauses",
    )
    start_date = models.DateField()
    end_date = models.DateField()

    class Meta:
        ordering = ["start_date"]

    def __str__(self):
        return (
            f"{self.membership.member} "
            f"paused {self.start_date} to {self.end_date}"
        )


class TransferScreenshot(models.Model):
    payment = models.OneToOneField(
        Payment,
        on_delete=models.CASCADE,
        related_name="screenshot",
    )
    image = models.BinaryField()
    content_type = models.CharField(max_length=20)
    uploaded_at = models.DateTimeField(auto_now_add=True)
