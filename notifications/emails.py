"""Builds and sends every email. Each send is written to EmailLog, sent or failed."""
import logging

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.templatetags.static import static
from django.urls import reverse
from django.utils import timezone
from django.utils.dateformat import format as format_date

from .models import EmailLog

logger = logging.getLogger(__name__)


def site_url(path=""):
    return settings.SITE_URL.rstrip("/") + path


def money(amount):
    """1350 -> "1,350", 1350.5 -> "1,350.50"."""
    if amount == int(amount):
        return f"{int(amount):,}"
    return f"{amount:,.2f}"


def day(value):
    return format_date(value, "M j, Y")


def name_of(user):
    return user.first_name or user.get_full_name() or "there"


def send(member, kind, subject, context, attachment=None, message=None, promo_code=None):
    """Sends one email to a member and records it. Never raises, so a mail
    problem cannot break a payment or a booking."""
    context = {
        "subject": subject,
        "site_url": site_url(),
        "pulse_url": site_url(static("images/email-pulse.png")),
        "settings_url": site_url(reverse("profile_edit")),
        **context,
    }
    text = render_to_string("emails/email.txt", context)
    html = render_to_string("emails/email.html", context)
    email = EmailMultiAlternatives(subject, text, to=[member.email])
    email.attach_alternative(html, "text/html")
    if attachment:
        email.attach(*attachment)

    log = EmailLog(
        member=member,
        to_email=member.email,
        kind=kind,
        subject=subject,
        attachment=attachment[0] if attachment else "",
        message=message,
        promo_code=promo_code,
        sent_at=timezone.now(),
    )
    try:
        email.send()
    except Exception as error:
        logger.exception("Email %s to %s failed", kind, member.email)
        log.status = EmailLog.Status.FAILED
        log.error = str(error)[:200]
    else:
        log.status = EmailLog.Status.SENT
    log.save()
    return log


def pass_card(membership, status_label, status_color):
    return {
        "status": status_label,
        "status_color": status_color,
        "plan": membership.plan.name,
        "line2": f"{membership.plan.duration_days} days membership",
        "member": membership.member.get_full_name() or membership.member.email,
        "valid": f"{format_date(membership.start_date, 'M j')} to {day(membership.end_date)}",
    }


def send_booking_confirmation(booking):
    gym_class = booking.gym_class
    trainer = gym_class.trainer
    when = f"{format_date(booking.class_date, 'D, M j')} at {gym_class.class_time:%H:%M}"
    subject = f"You are booked for {gym_class.name}"
    return send(
        booking.member,
        EmailLog.Kind.BOOKING,
        subject,
        {
            "preheader": f"{when} with {trainer.get_full_name() or trainer.email}",
            "title": subject,
            "intro": f"Hi {name_of(booking.member)}, your spot is saved. Show your check-in code at the desk when you arrive.",
            "facts": [
                ("Class", gym_class.name),
                ("When", when),
                ("Length", f"{gym_class.duration_minutes} minutes"),
                ("Trainer", trainer.get_full_name() or trainer.email),
            ],
            "after": "Plans changed? Cancel from My Bookings so someone on the waitlist gets your spot.",
            "button_label": "See my bookings",
            "button_url": site_url(reverse("my_bookings")),
        },
    )


def send_membership_change(membership, change):
    """change is "FROZEN" for now. Paid subscribes and renewals are told in the invoice email."""
    titles = {
        "FROZEN": ("Your membership is frozen", f"Your membership is frozen until {day(membership.frozen_until)}"),
    }
    title, subject = titles[change]
    facts = [("Change", "Frozen"), ("Plan", membership.plan.name)]
    if membership.frozen_until:
        facts.append(("Frozen until", day(membership.frozen_until)))
    facts.append(("New end date", day(membership.end_date)))
    return send(
        membership.member,
        EmailLog.Kind.MEMBERSHIP,
        subject,
        {
            "preheader": f"Your plan now ends on {day(membership.end_date)}",
            "title": title,
            "intro": f"Hi {name_of(membership.member)}, your end date moved forward by the days you froze.",
            "pass": pass_card(membership, "Frozen", "#7cb7e8"),
            "facts": facts,
            "button_label": "Open my membership",
            "button_url": site_url(reverse("my_membership")),
        },
    )


def invoice_file_name(payment):
    return f"Nabd-invoice-{payment.invoice_number[:8]}.pdf"


def send_invoice(payment):
    from .invoice_pdf import invoice_pdf

    membership = payment.membership
    renewed = membership.last_action == membership.Action.RENEW
    facts = [
        ("Invoice", payment.invoice_number[:8]),
        (payment.plan.name, f"{money(payment.subtotal)} EGP"),
    ]
    if payment.promo_code_id:
        facts.append((payment.promo_code.code, f"\u2212{money(payment.discount_amount)} EGP"))
    facts += [
        ("Paid", f"{money(payment.amount)} EGP"),
        ("Method", payment.get_payment_method_display()),
        ("Date", format_date(timezone.localtime(payment.payment_date), "M j, Y, H:i")),
    ]
    subject = f"Your Nabd receipt for {payment.plan.name}"
    return send(
        payment.member,
        EmailLog.Kind.INVOICE,
        subject,
        {
            "preheader": f"{money(payment.amount)} EGP paid. Invoice attached as PDF",
            "title": "Payment received",
            "intro": (
                f"Hi {name_of(payment.member)}, thank you. "
                f"Your membership is {'renewed' if renewed else 'active'} until {day(membership.end_date)}. "
                "Your invoice is attached to this email as a PDF."
            ),
            "pass": pass_card(membership, "Active", "#4cc38a"),
            "facts": facts,
            "attachment_name": invoice_file_name(payment),
            "button_label": "See payment history",
            "button_url": site_url(reverse("payment_history")),
        },
        attachment=(invoice_file_name(payment), invoice_pdf(payment), "application/pdf"),
    )