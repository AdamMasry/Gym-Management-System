"""Win-back emails (#45).

Motivational: an active member with no check-in for 7 days. No promo code.
A second one only after the member checked in again and went quiet again.

Renewal: 30 days after a membership ended without a renewal. Comes with a
10% one-use code that only this member can use. A member gets at most one
code in 6 months and two in 12 months.

The same message is never sent twice in a row to one member.
"""
import secrets
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from memberships.models import CheckIn, Membership, PromoCode

from . import emails
from .models import EmailLog, WinbackMessage

QUIET_DAYS = 7
RENEW_AFTER_DAYS = 30
CODE_PERCENT = Decimal("10")
CODE_VALID_DAYS = 30
ONE_CODE_DAYS = 182
TWO_CODES_DAYS = 365
WINBACK_KINDS = (EmailLog.Kind.MOTIVATIONAL, EmailLog.Kind.RENEWAL)


@dataclass
class Candidate:
    member: User
    kind: str
    membership: Membership
    message: WinbackMessage | None = None
    reason: str = ""
    last_check_in: object = None
    days_quiet: int = 0
    details: dict = field(default_factory=dict)

    @property
    def ready(self):
        return not self.reason and self.message is not None


def last_check_in_day(member):
    check_in = CheckIn.objects.filter(member=member).order_by("-checked_at").first()
    return timezone.localtime(check_in.checked_at).date() if check_in else None


def last_winback(member):
    return (
        EmailLog.objects
        .filter(member=member, kind__in=WINBACK_KINDS, status=EmailLog.Status.SENT)
        .order_by("-sent_at", "-id")
        .first()
    )


def next_message(member, kind):
    """The next active message of this kind, never the one this member got last."""
    messages = list(WinbackMessage.objects.filter(kind=kind, is_active=True))
    if not messages:
        return None
    last = last_winback(member)
    last_id = last.message_id if last else None
    if last_id is None:
        return messages[0]
    ids = [message.pk for message in messages]
    if last_id in ids:
        start = ids.index(last_id) + 1
        ordered = messages[start:] + messages[:start]
    else:
        ordered = messages
    for message in ordered:
        if message.pk != last_id:
            return message
    return None


def code_block_reason(member, today):
    """Why this member cannot get a new code yet, or ""."""
    codes = PromoCode.objects.filter(
        member=member,
        source=PromoCode.Source.WINBACK,
    ).order_by("-created_at")
    latest = codes.first()
    if latest:
        got = timezone.localtime(latest.created_at).date()
        if (today - got).days < ONE_CODE_DAYS:
            allowed = got + timedelta(days=ONE_CODE_DAYS)
            return f"Got a code on {got:%b} {got.day}. Next code allowed {allowed:%b} {allowed.day}, {allowed.year}"
    since = timezone.now() - timedelta(days=TWO_CODES_DAYS)
    if codes.filter(created_at__gte=since).count() >= 2:
        return "Already got 2 codes in the last 12 months"
    return ""


def motivational_candidates(today):
    found = []
    memberships = (
        Membership.objects
        .filter(member__is_active=True, member__role=User.Role.MEMBER, end_date__gte=today)
        .select_related("member", "plan")
    )
    for membership in memberships:
        if membership.status != Membership.Status.ACTIVE:
            continue
        member = membership.member
        last_day = last_check_in_day(member)
        since = max(filter(None, [last_day, membership.start_date]))
        quiet = (today - since).days
        if quiet < QUIET_DAYS:
            continue
        candidate = Candidate(
            member=member,
            kind=EmailLog.Kind.MOTIVATIONAL,
            membership=membership,
            last_check_in=last_day,
            days_quiet=quiet,
        )
        last_sent = (
            EmailLog.objects
            .filter(member=member, kind=EmailLog.Kind.MOTIVATIONAL, status=EmailLog.Status.SENT)
            .order_by("-sent_at")
            .first()
        )
        if last_sent and not CheckIn.objects.filter(member=member, checked_at__gt=last_sent.sent_at).exists():
            sent_day = timezone.localtime(last_sent.sent_at).date()
            candidate.reason = f"Waiting for a check-in after the last email ({sent_day:%b} {sent_day.day})"
        else:
            candidate.message = next_message(member, EmailLog.Kind.MOTIVATIONAL)
            if candidate.message is None:
                candidate.reason = "No other active motivational message"
        found.append(candidate)
    return found


def renewal_candidates(today):
    found = []
    cutoff = today - timedelta(days=RENEW_AFTER_DAYS)
    memberships = (
        Membership.objects
        .filter(member__is_active=True, member__role=User.Role.MEMBER, end_date__lte=cutoff)
        .select_related("member", "plan")
    )
    for membership in memberships:
        member = membership.member
        already = EmailLog.objects.filter(
            member=member,
            kind=EmailLog.Kind.RENEWAL,
            status=EmailLog.Status.SENT,
            sent_at__date__gt=membership.end_date,
        ).exists()
        if already:
            continue
        candidate = Candidate(member=member, kind=EmailLog.Kind.RENEWAL, membership=membership)
        candidate.reason = code_block_reason(member, today)
        if not candidate.reason:
            candidate.message = next_message(member, EmailLog.Kind.RENEWAL)
            if candidate.message is None:
                candidate.reason = "No other active renewal message"
        found.append(candidate)
    return found


def candidates(today=None):
    today = today or timezone.localdate()
    return motivational_candidates(today) + renewal_candidates(today)


def make_code(member, today):
    first = "".join(ch for ch in (member.first_name or "MEMBER").upper() if ch.isalnum())[:10] or "MEMBER"
    while True:
        code = f"BACK-{first}-{secrets.token_hex(2).upper()[:3]}"
        if not PromoCode.objects.filter(code=code).exists():
            break
    return PromoCode.objects.create(
        code=code,
        discount_type=PromoCode.DiscountType.PERCENTAGE,
        discount_value=CODE_PERCENT,
        expiry_date=today + timedelta(days=CODE_VALID_DAYS),
        max_uses=1,
        member=member,
        source=PromoCode.Source.WINBACK,
    )


def fill(text, values):
    for key, value in values.items():
        text = text.replace("{" + key + "}", str(value))
    return text


@transaction.atomic
def send(candidate, today=None):
    """Sends one win-back email. Returns the EmailLog, or None when the member is not ready."""
    today = today or timezone.localdate()
    if not candidate.ready:
        return None
    member = candidate.member
    membership = candidate.membership
    ended = membership.end_date
    values = {
        "first_name": member.first_name or "there",
        "days_quiet": candidate.days_quiet,
        "plan": membership.plan.name,
        "ended_on": f"{ended:%b} {ended.day}",
        "code": "",
        "code_expires": "",
    }
    promo = None
    facts = []
    if candidate.kind == EmailLog.Kind.RENEWAL:
        promo = make_code(member, today)
        values["code"] = promo.code
        values["code_expires"] = emails.day(promo.expiry_date)
        facts = [
            ("Your code", promo.code),
            ("Discount", "10% off any plan"),
            ("Works", "Once, only for you"),
            ("Use it before", emails.day(promo.expiry_date)),
        ]
        button = ("Choose a plan with 10% off", emails.site_url(reverse("subscribe") + f"?code={promo.code}"))
        after = "The button opens the subscribe page with your code filled in."
    else:
        if candidate.last_check_in:
            facts.append(("Last check-in", emails.day(candidate.last_check_in)))
        facts.append(("Membership", f"Active until {emails.day(membership.end_date)}"))
        button = ("See this week's classes", emails.site_url(reverse("class_schedule")))
        after = ""
    message = candidate.message
    subject = fill(message.subject, values)
    paragraphs = [part.strip() for part in fill(message.body, values).split("\n\n") if part.strip()]
    log = emails.send(
        member,
        candidate.kind,
        subject,
        {
            "preheader": paragraphs[0] if paragraphs else subject,
            "title": subject,
            "paragraphs": paragraphs,
            "facts": facts,
            "after": after,
            "button_label": button[0],
            "button_url": button[1],
        },
        message=message,
        promo_code=promo,
    )
    if promo and log.status == EmailLog.Status.FAILED:
        # The member never saw the code, so it must not count toward the limits.
        promo.delete()
    return log


def run(today=None):
    """Sends every ready win-back email. Returns how many were sent."""
    today = today or timezone.localdate()
    sent = 0
    for candidate in candidates(today):
        log = send(candidate, today)
        if log and log.status == EmailLog.Status.SENT:
            sent += 1
    return sent