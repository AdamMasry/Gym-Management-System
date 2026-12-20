"""The front desk: today's activity, members to collect from and payments taken by staff."""

from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F, Q
from django.db.models.functions import Coalesce, TruncDate
from django.utils import timezone

from accounts.models import User

from .models import CheckIn, Membership, Payment, PromoCode

EXPIRING_DAYS = 7
FEED_ROWS = 10
UNPAID_ROWS = 5


def feed_context():
    """Today's check-ins and payments in one list, newest first."""
    today = timezone.localdate()
    check_ins = CheckIn.objects.filter(checked_at__date=today).select_related("member")
    payments = Payment.objects.filter(payment_date__date=today).select_related("member")

    feed = [
        {"time": c.checked_at, "member": c.member, "amount": None}
        for c in check_ins[:FEED_ROWS]
    ] + [
        {"time": p.payment_date, "member": p.member, "amount": p.amount}
        for p in payments[:FEED_ROWS]
    ]
    feed.sort(key=lambda row: row["time"], reverse=True)

    return {
        "feed": feed[:FEED_ROWS],
        "desk_stats": {
            "check_ins": check_ins.count(),
            "payments": payments.count(),
            "ending": Membership.objects.filter(
                member__role=User.Role.MEMBER,
                end_date__gte=today,
                end_date__lte=today + timedelta(days=EXPIRING_DAYS),
            ).count(),
        },
    }


def unpaid_members():
    """Active member accounts with no membership or an expired one, most recent first."""
    return (
        User.objects.filter(role=User.Role.MEMBER, is_active=True)
        .filter(
            Q(membership__isnull=True)
            | Q(membership__end_date__lt=timezone.localdate())
        )
        .select_related("membership__plan")
        .annotate(since=Coalesce("membership__end_date", TruncDate("date_joined")))
        .order_by("-since", "first_name", "email")
    )


def desk_context():
    unpaid = unpaid_members()
    return {
        "unpaid": unpaid[:UNPAID_ROWS],
        "unpaid_total": unpaid.count(),
        **feed_context(),
    }


def is_current(membership):
    return membership is not None and membership.status != Membership.Status.EXPIRED


def end_date_text(membership):
    return membership.end_date.isoformat() if membership else ""


def use_promo_code(code, plan):
    """Takes one use of the code. Returns (promo code, discount)."""
    promo = PromoCode.objects.filter(code=code).first()
    if promo is None:
        raise ValidationError("This promo code does not exist.")

    discount = promo.calculate_discount(plan.price)
    updated = PromoCode.objects.filter(
        pk=promo.pk,
        is_active=True,
        expiry_date__gte=timezone.localdate(),
        used_count__lt=F("max_uses"),
    ).update(used_count=F("used_count") + 1)
    if updated != 1:
        raise ValidationError("This promo code is no longer available.")
    return promo, discount


@transaction.atomic
def take_payment(member, seen_end_date, payment_method, plan=None, promo_code=""):
    """Records a payment taken by staff.

    A current membership is renewed on its own plan. Otherwise the member
    starts the chosen plan today. seen_end_date is the end date staff saw on
    the page, so a double click or an old page cannot charge a member twice.
    """
    User.objects.select_for_update().get(pk=member.pk)
    membership = Membership.objects.filter(member=member).select_related("plan").first()

    if end_date_text(membership) != seen_end_date:
        raise ValidationError(
            "This membership changed after you opened the page. Check the dates, then try again."
        )

    promo, discount = None, 0
    if is_current(membership):
        membership.renew()
        plan = membership.plan
    else:
        if promo_code:
            promo, discount = use_promo_code(promo_code, plan)
        membership = Membership.subscribe(member, plan)

    payment = Payment(
        member=member,
        membership=membership,
        plan=plan,
        amount=plan.price - discount,
        discount_amount=discount,
        promo_code=promo,
        payment_method=payment_method,
    )
    payment.full_clean()
    payment.save()
    return payment
