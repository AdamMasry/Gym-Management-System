from decimal import Decimal, ROUND_HALF_UP
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.conf import settings
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from accounts.models import User

from .models import Membership, Payment, PromoCode, TransferScreenshot


TRANSFER_METHODS = (
    Payment.PaymentMethod.INSTAPAY,
    Payment.PaymentMethod.EWALLET,
)
GYM_METHODS = (
    Payment.PaymentMethod.CASH,
    Payment.PaymentMethod.CARD,
    Payment.PaymentMethod.BANK_TRANSFER,
)
DESK_METHODS = (
    Payment.PaymentMethod.CASH,
    Payment.PaymentMethod.CARD,
    Payment.PaymentMethod.BANK_TRANSFER,
    Payment.PaymentMethod.INSTAPAY,
    Payment.PaymentMethod.EWALLET,
)


class PromoCodeError(ValidationError):
    pass


def use_promo_code(code, plan, member=None):
    """Takes one use of the code. Returns (promo code, discount)."""
    promo = PromoCode.objects.filter(code=code).first()
    if promo is None:
        raise PromoCodeError("This promo code does not exist.")

    try:
        discount = promo.calculate_discount(plan.price, member)
    except ValidationError as error:
        raise PromoCodeError(error.messages) from error

    updated = PromoCode.objects.filter(
        pk=promo.pk,
        is_active=True,
        expiry_date__gte=timezone.localdate(),
        used_count__lt=F("max_uses"),
    ).update(used_count=F("used_count") + 1)
    if updated != 1:
        raise PromoCodeError("This promo code is no longer available.")
    return promo, discount


@transaction.atomic
def create_payment(
    member,
    plan,
    payment_method,
    membership=None,
    promo_code="",
):
    promo = None
    discount_amount = Decimal("0.00")
    if promo_code:
        promo, discount_amount = use_promo_code(promo_code, plan, member)

    amount = (plan.price - discount_amount).quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP,
    )
    payment = Payment(
        member=member,
        membership=membership,
        plan=plan,
        amount=amount,
        discount_amount=discount_amount,
        promo_code=promo,
        payment_method=payment_method,
        status=Payment.Status.PENDING,
    )
    payment.full_clean()
    payment.save()
    return payment


@transaction.atomic
def mark_paid(payment):
    User.objects.select_for_update().get(pk=payment.member_id)
    payment = Payment.objects.select_for_update().get(pk=payment.pk)

    if payment.status == Payment.Status.PAID:
        return payment

    if payment.status == Payment.Status.FAILED:
        if payment.promo_code_id:
            PromoCode.objects.filter(pk=payment.promo_code_id).update(
                used_count=F("used_count") + 1
            )

    membership = Membership.objects.filter(member_id=payment.member_id).first()
    renewing = payment.membership_id is not None
    same_plan = membership and membership.plan_id == payment.plan_id
    not_expired = membership and membership.status != Membership.Status.EXPIRED

    if same_plan and (renewing or not_expired):
        membership.renew()
    else:
        membership = Membership.subscribe(
            payment.member,
            payment.plan,
        )

    payment.membership = membership
    payment.status = Payment.Status.PAID
    payment.payment_date = timezone.now()
    payment.review_note = ""
    payment.save()
    paid_pk = payment.pk
    transaction.on_commit(lambda: email_invoice(paid_pk))
    return payment


def email_invoice(payment_pk):
    """Sends the invoice email with the PDF once the payment is saved."""
    from notifications import emails

    payment = (
        Payment.objects
        .select_related("member", "plan", "membership__plan", "membership__member", "promo_code")
        .get(pk=payment_pk)
    )
    emails.send_invoice(payment)


@transaction.atomic
def mark_failed(payment):
    User.objects.select_for_update().get(pk=payment.member_id)
    payment = Payment.objects.select_for_update().get(pk=payment.pk)

    if payment.status != Payment.Status.PENDING:
        return payment

    payment.status = Payment.Status.FAILED
    payment.save()
    if payment.promo_code_id:
        PromoCode.objects.filter(
            pk=payment.promo_code_id,
            used_count__gt=0,
        ).update(used_count=F("used_count") - 1)
    return payment


@transaction.atomic
def start_payment(
    member,
    plan,
    payment_method,
    renewing=False,
    promo_code="",
):
    User.objects.select_for_update().get(pk=member.pk)
    close_open_payments(member)

    membership = Membership.objects.filter(member=member).first()
    if not renewing and membership and membership.status != Membership.Status.EXPIRED:
        raise ValidationError(
            "You already have a membership. Renew it instead."
        )

    if (
        renewing
        and membership
        and membership.status == Membership.Status.FROZEN
        and membership.last_action == Membership.Action.RENEW
    ):
        raise ValidationError(
            "This frozen membership was already renewed. "
            "Wait until the freeze ends."
        )

    current = membership if renewing else None
    payment = create_payment(
        member,
        plan,
        payment_method,
        membership=current,
        promo_code=promo_code,
    )
    if (
        payment.payment_method in GYM_METHODS
        or payment.amount == Decimal("0.00")
    ):
        return mark_paid(payment)
    return payment


def member_methods():
    methods = list(GYM_METHODS)
    if method_ready("INSTAPAY_NUMBER"):
        methods.append(Payment.PaymentMethod.INSTAPAY)
    if method_ready("EWALLET_NUMBER"):
        methods.append(Payment.PaymentMethod.EWALLET)
    from . import paymob
    if paymob.is_ready():
        methods.append(Payment.PaymentMethod.ONLINE)
    return methods


def method_ready(name):
    value = getattr(settings, name, "")
    return bool(value and not str(value).startswith("<"))


def is_waiting(payment):
    if payment.status != Payment.Status.PENDING:
        return False
    if payment.review_note:
        return True
    return TransferScreenshot.objects.filter(payment_id=payment.pk).exists()


def open_payment(member):
    return (
        Payment.objects
        .filter(member=member, status=Payment.Status.PENDING)
        .annotate(screenshot_at=F("screenshot__uploaded_at"))
        .order_by("-payment_date")
        .first()
    )


@transaction.atomic
def close_open_payments(member):
    User.objects.select_for_update().get(pk=member.pk)
    pending = list(
        Payment.objects
        .select_for_update()
        .filter(member=member, status=Payment.Status.PENDING)
    )
    for payment in pending:
        if is_waiting(payment):
            raise ValidationError(
                "A payment is already waiting for approval."
            )
    for payment in pending:
        mark_failed(payment)


def waiting_payments():
    return (
        Payment.objects
        .filter(status=Payment.Status.PENDING)
        .filter(
            Q(review_note__gt="")
            | Q(screenshot__isnull=False)
        )
        .select_related("member", "plan")
        .annotate(screenshot_at=F("screenshot__uploaded_at"))
        .order_by("payment_date")
    )


@transaction.atomic
def decide(pk, approve):
    User.objects.select_for_update().get(pk=Payment.objects.get(pk=pk).member_id)
    payment = Payment.objects.select_for_update().select_related("plan").get(pk=pk)
    if not is_waiting(payment):
        return payment
    if approve:
        return mark_paid(payment)
    return mark_failed(payment)


@transaction.atomic
def hold_for_admin(payment, message):
    User.objects.select_for_update().get(pk=payment.member_id)
    payment = Payment.objects.select_for_update().get(pk=payment.pk)
    if payment.status == Payment.Status.PAID:
        return payment
    if payment.status == Payment.Status.FAILED:
        if payment.promo_code_id:
            PromoCode.objects.filter(pk=payment.promo_code_id).update(
                used_count=F("used_count") + 1
            )
    payment.status = Payment.Status.PENDING
    payment.review_note = str(message)[:200]
    payment.save(update_fields=["status", "review_note"])
    return payment


@transaction.atomic
def expire_abandoned():
    cutoff_online = timezone.now() - timedelta(hours=1)
    cutoff_transfer = timezone.now() - timedelta(hours=24)
    candidates = (
        Payment.objects
        .filter(status=Payment.Status.PENDING)
        .filter(
            Q(payment_method=Payment.PaymentMethod.ONLINE,
              payment_date__lt=cutoff_online)
            | Q(payment_method__in=TRANSFER_METHODS,
              payment_date__lt=cutoff_transfer)
        )
        .annotate(screenshot_at=F("screenshot__uploaded_at"))
    )
    closed = 0
    for candidate in candidates:
        User.objects.select_for_update().get(pk=candidate.member_id)
        payment = (
            Payment.objects
            .select_for_update()
            .get(pk=candidate.pk)
        )
        if payment.status != Payment.Status.PENDING or is_waiting(payment):
            continue
        mark_failed(payment)
        closed += 1
    return closed
