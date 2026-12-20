from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from accounts.models import User

from .models import Membership, Payment, PromoCode


TRANSFER_METHODS = (
    Payment.PaymentMethod.INSTAPAY,
    Payment.PaymentMethod.EWALLET,
)
GYM_METHODS = (
    Payment.PaymentMethod.CASH,
    Payment.PaymentMethod.CARD,
    Payment.PaymentMethod.BANK_TRANSFER,
)


class PromoCodeError(ValidationError):
    pass


def use_promo_code(code, plan):
    """Takes one use of the code. Returns (promo code, discount)."""
    promo = PromoCode.objects.filter(code=code).first()
    if promo is None:
        raise PromoCodeError("This promo code does not exist.")

    try:
        discount = promo.calculate_discount(plan.price)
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
        promo, discount_amount = use_promo_code(promo_code, plan)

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
    return payment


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
    return mark_paid(payment)


def member_methods():
    return list(GYM_METHODS)
