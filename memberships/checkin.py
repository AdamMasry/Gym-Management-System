"""Gym check-in: the signed QR code, the QR image and the access decision."""

import io
import re
from datetime import timedelta

import qrcode
import qrcode.image.svg
from django.core import signing
from django.db import transaction
from django.utils import timezone
from django.utils.dateformat import format as format_date
from django.utils.safestring import mark_safe

from accounts.models import User

from .models import CheckIn, Membership

CODE_SALT = "nabd.memberships.check-in"
CODE_MAX_AGE = 10 * 60
RECENT_WINDOW = timedelta(minutes=2)


def make_code(member):
    return signing.dumps(member.pk, salt=CODE_SALT)


def read_code(code):
    return signing.loads(code, salt=CODE_SALT, max_age=CODE_MAX_AGE)


def qr_svg(text):
    image = qrcode.make(
        text,
        image_factory=qrcode.image.svg.SvgPathImage,
        border=2,
    )
    buffer = io.BytesIO()
    image.save(buffer)
    svg = buffer.getvalue().decode("utf-8")
    svg = re.sub(r"^\s*<\?xml[^>]*\?>\s*", "", svg)
    # Safe to print: the SVG is made by the qrcode library, not typed by a user.
    return mark_safe(svg)


def find_member(text):
    """Returns (user or None, error). Digits are an ID, "@" is an email, anything else is a signed code."""
    text = text.strip()

    if text.isdecimal() and len(text) <= 12:
        return User.objects.filter(pk=int(text)).first(), ""

    if "@" in text:
        return User.objects.filter(email__iexact=text).first(), ""

    try:
        member_id = read_code(text)
    except signing.SignatureExpired:
        return None, "Code expired, ask the member to open Check In again"
    except signing.BadSignature:
        return None, "Invalid code, this is not a Nabd check-in code"

    return User.objects.filter(pk=member_id).first(), ""


def end_freeze(membership):
    today = timezone.localdate()
    unused_days = (membership.frozen_until - today).days
    membership.end_date -= timedelta(days=unused_days)
    membership.frozen_until = None
    membership.save(update_fields=["end_date", "frozen_until"])

    for pause in membership.pauses.filter(end_date__gte=today):
        if pause.start_date == today:
            pause.delete()
        else:
            pause.end_date = today - timedelta(days=1)
            pause.save(update_fields=["end_date"])


@transaction.atomic
def decide(member, staff):
    """Decides if the member may enter. A CheckIn is saved only when access is granted."""
    result = {
        "granted": False,
        "member": None,
        "membership": None,
        "check_in": None,
        "reason": "",
        "freeze_ended": False,
    }

    if member is None or member.role != User.Role.MEMBER:
        result["reason"] = "No member found for this code"
        return result

    result["member"] = member

    membership = (
        Membership.objects.filter(member=member).select_related("plan").first()
    )

    if membership is None:
        result["reason"] = "No membership"
        return result

    result["membership"] = membership
    status = membership.status

    if status == Membership.Status.EXPIRED:
        end_text = format_date(membership.end_date, "M j, Y")
        result["reason"] = f"Membership expired on {end_text}"
        return result

    if status == Membership.Status.FROZEN:
        end_freeze(membership)
        result["freeze_ended"] = True

    result["check_in"] = CheckIn.objects.create(member=member, recorded_by=staff)
    result["granted"] = True
    return result


def check_in_by_text(text, staff):
    """Finds the member for the typed or scanned text and decides if they may enter."""
    member, error = find_member(text)
    if error:
        return {"granted": False, "member": None, "reason": error}
    return decide(member, staff)
