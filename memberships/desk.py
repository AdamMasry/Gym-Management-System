"""The front desk: today's activity, members to collect from and payments taken by staff."""

from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.db.models.functions import Coalesce, TruncDate
from django.utils import timezone

from accounts.models import User

from . import payments
from .models import CheckIn, Membership, Payment

EXPIRING_DAYS = 7
FEED_ROWS = 10
UNPAID_ROWS = 5


def feed_context():
    """Today's check-ins and payments in one list, newest first."""
    today = timezone.localdate()
    check_ins = CheckIn.objects.filter(checked_at__date=today).select_related("member")
    paid_payments = (
        Payment.objects
        .filter(payment_date__date=today, status=Payment.Status.PAID)
        .select_related("member")
    )

    feed = [
        {"time": c.checked_at, "member": c.member, "amount": None}
        for c in check_ins[:FEED_ROWS]
    ] + [
        {"time": p.payment_date, "member": p.member, "amount": p.amount}
        for p in paid_payments[:FEED_ROWS]
    ]
    feed.sort(key=lambda row: row["time"], reverse=True)

    return {
        "feed": feed[:FEED_ROWS],
        "desk_stats": {
            "check_ins": check_ins.count(),
            "payments": paid_payments.count(),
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


@transaction.atomic
def take_payment(member, seen_end_date, payment_method, plan=None, promo_code=""):
    """Records a payment taken by staff.

    A current membership is renewed on its own plan. Otherwise the member
    starts the chosen plan today. seen_end_date is the end date staff saw on
    the page, so a double click or an old page cannot charge a member twice.
    """
    User.objects.select_for_update().get(pk=member.pk)
    if payment_method not in payments.DESK_METHODS:
        raise ValidationError("Online Payment is not available at the desk.")
    payments.close_open_payments(member)
    membership = Membership.objects.filter(member=member).select_related("plan").first()

    if end_date_text(membership) != seen_end_date:
        raise ValidationError(
            "This membership changed after you opened the page. Check the dates, then try again."
        )

    if is_current(membership):
        plan = membership.plan
        membership_for_payment = membership
    else:
        membership_for_payment = None

    payment = payments.create_payment(
        member,
        plan,
        payment_method,
        membership=membership_for_payment,
        promo_code="" if is_current(membership) else promo_code,
    )
    return payments.mark_paid(payment)
