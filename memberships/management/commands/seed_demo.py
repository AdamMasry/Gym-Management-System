"""Fills the database with demo data for a presentation.

    set DEMO_PASSWORD=...            (PowerShell: $env:DEMO_PASSWORD = "...")
    python manage.py seed_demo            shows what it would do, changes nothing
    python manage.py seed_demo --confirm  creates or refreshes the demo data

Safety:
- Demo accounts use the reserved .invalid domain, so no address belongs to a person.
- While it runs, every email goes to a backend that drops it, and Brevo, SMTP and
  Paymob are blocked, whatever the settings say.
- Demo accounts are reused, never deleted. On a second run only rows that belong
  to demo accounts are replaced. Real accounts and their data are never changed.
- Everything happens in one transaction: if anything fails, nothing is saved.

History is made with the project's own code (payments, freezes, bookings,
win-back) while a clock override replays past days, so every page agrees.
"""
import contextlib
import io
import logging
import os
import random
from datetime import datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.mail.backends.base import BaseEmailBackend
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q
from django.test.utils import override_settings
from django.utils import timezone

from accounts.models import TodoItem, User
from health.models import HealthResult, TargetWeight, WeightEntry
from memberships import desk, payments
from memberships.models import (
    CheckIn,
    Membership,
    MembershipPause,
    MembershipPlan,
    Payment,
    PromoCode,
    TransferScreenshot,
)
from notifications import winback
from notifications.brevo import BrevoError
from notifications.models import EmailLog, WinbackMessage
from training.badges import award_badges
from training.models import (
    Badge,
    Booking,
    Exercise,
    GymClass,
    LiftLog,
    Message,
    PlanExercise,
    TrainerAssignment,
    TrainerProfile,
    WaitlistEntry,
    WeightLog,
    WorkoutPlan,
)

DOMAIN = "demo.nabd.invalid"
ACCOUNTS_FILE = "demo_accounts.txt"
REAL_NOW = timezone.now

# Every-member demo codes start with DEMO- so they can never be mixed up with
# real codes. Member-only codes belong to a demo member and go with them.
DEMO_CODE_PREFIX = "DEMO-"

PLANS = {
    "student": ("Student Monthly", 30, "700.00"),
    "monthly": ("Monthly", 30, "950.00"),
    "quarterly": ("Quarterly", 90, "2550.00"),
    "half": ("Half-Year", 180, "4800.00"),
    "annual": ("Annual", 365, "8400.00"),
}
INACTIVE_PLAN = ("Ramadan Offer", 30, "750.00")

STAFF = [
    ("omar.fathy", "Omar", "Fathy", User.Role.ADMIN, "Admin. Dashboard, payments to approve, Emails pages, promo codes"),
    ("rania.mostafa", "Rania", "Mostafa", User.Role.ADMIN, "Admin, second account"),
    ("nourhan.adel", "Nourhan", "Adel", User.Role.RECEPTIONIST, "Front Desk with today's check-ins and payments"),
    ("mahmoud.saber", "Mahmoud", "Saber", User.Role.RECEPTIONIST, "Front Desk, second account"),
    ("karim.abdelaziz", "Karim", "Abdelaziz", User.Role.TRAINER, "Trainer, strength. 4 members, plans, messages"),
    ("salma.hegazy", "Salma", "Hegazy", User.Role.TRAINER, "Trainer, yoga and mobility"),
    ("youssef.mansour", "Youssef", "Mansour", User.Role.TRAINER, "Trainer, boxing. Boxing Basics is full with a waitlist"),
    ("dina.farouk", "Dina", "Farouk", User.Role.TRAINER, "Trainer, pilates and ladies strength"),
]

PROFILES = {
    "karim.abdelaziz": ("Strength and powerlifting", "Coached powerlifting for 9 years. Builds programs around the big three lifts and good form."),
    "salma.hegazy": ("Yoga and mobility", "Certified yoga teacher. Helps members move better, recover faster and stay free of injuries."),
    "youssef.mansour": ("Boxing and HIIT", "Former amateur boxer. Fast, hard classes that build fitness and footwork."),
    "dina.farouk": ("Pilates and women's strength", "Pilates instructor and strength coach for women who want to train with confidence."),
}

CLASSES = [
    ("karim.abdelaziz", "Strength Foundations", GymClass.Day.MONDAY, time(18, 0), 60, 12),
    ("karim.abdelaziz", "Powerlifting Club", GymClass.Day.WEDNESDAY, time(19, 0), 75, 10),
    ("salma.hegazy", "Morning Yoga", GymClass.Day.SATURDAY, time(8, 0), 60, 15),
    ("salma.hegazy", "Mobility Flow", GymClass.Day.TUESDAY, time(7, 30), 45, 12),
    ("youssef.mansour", "Boxing Basics", GymClass.Day.THURSDAY, time(19, 30), 60, 6),
    ("youssef.mansour", "HIIT Express", GymClass.Day.SUNDAY, time(18, 30), 30, 14),
    ("dina.farouk", "Pilates Core", GymClass.Day.MONDAY, time(10, 0), 50, 10),
    ("dina.farouk", "Ladies Strength", GymClass.Day.WEDNESDAY, time(11, 0), 60, 8),
]
FULL_CLASS = "Boxing Basics"


class QuietBackend(BaseEmailBackend):
    """Accepts every email and sends nothing."""

    def send_messages(self, email_messages):
        return len(list(email_messages))


class FailingBackend(BaseEmailBackend):
    """Fails like Brevo does when it does not answer, for the failed rows in the Send Log."""

    def send_messages(self, email_messages):
        raise BrevoError("Brevo did not answer: The read operation timed out")


QUIET_MAILERS = {"default": {"BACKEND": f"{__name__}.QuietBackend"}}
FAILING_MAILERS = {"default": {"BACKEND": f"{__name__}.FailingBackend"}}


def blocked(*args, **kwargs):
    raise RuntimeError("seed_demo never contacts an outside service.")


def run_now(func, using=None, robust=False):
    """Stands in for transaction.on_commit, so emails go out (to QuietBackend)
    while the clock still shows the day they belong to."""
    func()


class Clock:
    """timezone.now() for the whole project while seeding. None means the real time."""

    def __init__(self):
        self.real = REAL_NOW()
        self.today = timezone.localtime(self.real).date()
        self.fixed = None

    def now(self):
        return self.fixed or REAL_NOW()

    def moment(self, days_ago, hour=10, minute=0):
        day = self.today - timedelta(days=days_ago)
        value = timezone.make_aware(datetime.combine(day, time(hour, minute)))
        return self.clamp(value)

    def clamp(self, value):
        latest = self.real - timedelta(minutes=1)
        return min(value, latest)

    def ago(self, minutes):
        return self.real - timedelta(minutes=minutes)

    @contextlib.contextmanager
    def at(self, value):
        old = self.fixed
        self.fixed = self.clamp(value)
        try:
            yield self.fixed
        finally:
            self.fixed = old

    def on(self, days_ago, hour=10, minute=0):
        return self.at(self.moment(days_ago, hour, minute))


def screenshot_png(text):
    """A small grey picture of a transfer receipt, as a stand-in for a real screenshot."""
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (180, 320), (236, 238, 240))
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 180, 44), fill=(52, 38, 94))
    draw.text((12, 16), "Transfer receipt", fill=(255, 255, 255))
    draw.ellipse((66, 70, 114, 118), fill=(76, 195, 138))
    draw.text((12, 140), "Transfer successful", fill=(30, 30, 30))
    draw.text((12, 170), text, fill=(30, 30, 30))
    for top in (210, 236, 262):
        draw.rectangle((12, top, 168, top + 10), fill=(205, 208, 212))
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def demo_users():
    return User.objects.filter(email__iendswith="@" + DOMAIN)


def demo_counts():
    """Rows that belong to demo accounts, model by model."""
    users = demo_users()
    return {
        "accounts": users.count(),
        "memberships": Membership.objects.filter(member__in=users).count(),
        "payments": Payment.objects.filter(member__in=users).count(),
        "transfer screenshots": TransferScreenshot.objects.filter(payment__member__in=users).count(),
        "promo codes": PromoCode.objects.filter(Q(member__in=users) | Q(code__startswith=DEMO_CODE_PREFIX)).count(),
        "check-ins": CheckIn.objects.filter(member__in=users).count(),
        "freeze and gap periods": MembershipPause.objects.filter(membership__member__in=users).count(),
        "classes": GymClass.objects.filter(trainer__in=users).count(),
        "bookings": Booking.objects.filter(member__in=users).count(),
        "waitlist entries": WaitlistEntry.objects.filter(member__in=users).count(),
        "trainer profiles": TrainerProfile.objects.filter(user__in=users).count(),
        "trainer assignments": TrainerAssignment.objects.filter(member__in=users).count(),
        "workout plans": WorkoutPlan.objects.filter(member__in=users).count(),
        "messages": Message.objects.filter(member__in=users).count(),
        "weight logs": WeightLog.objects.filter(member__in=users).count(),
        "lift logs": LiftLog.objects.filter(member__in=users).count(),
        "health results": HealthResult.objects.filter(member__in=users).count(),
        "health weight entries": WeightEntry.objects.filter(member__in=users).count(),
        "badges": Badge.objects.filter(member__in=users).count(),
        "to-do items": TodoItem.objects.filter(owner__in=users).count(),
        "emails in the send log": EmailLog.objects.filter(member__in=users).count(),
    }


class Command(BaseCommand):
    help = "Creates or refreshes demo data. Needs --confirm and the DEMO_PASSWORD environment variable."

    def add_arguments(self, parser):
        parser.add_argument("--confirm", action="store_true", help="Really write the demo data.")
        parser.add_argument(
            "--accounts-file",
            default=str(Path(settings.BASE_DIR) / ACCOUNTS_FILE),
            help="Where to write the list of demo accounts (email and role, no passwords).",
        )

    # The command -----------------------------------------------------------

    def handle(self, *args, **options):
        password = os.environ.get("DEMO_PASSWORD", "")
        accounts_file = Path(options["accounts_file"])

        if not options["confirm"]:
            self.describe(password)
            return

        if not password:
            raise CommandError(
                "DEMO_PASSWORD is not set. Set it first, for example in PowerShell: "
                '$env:DEMO_PASSWORD = "<a password>"'
            )
        try:
            validate_password(password)
        except ValidationError as error:
            raise CommandError("DEMO_PASSWORD does not meet the password rules: " + " ".join(error.messages))
        if accounts_file.name == ACCOUNTS_FILE and accounts_file.parent == Path(settings.BASE_DIR):
            self.check_gitignore()

        self.password = password
        self.rng = random.Random(2026)
        self.clock = Clock()
        self.notes = {}
        self.skipped = []

        with self.safe_world():
            with transaction.atomic():
                replaced = demo_users().exists()
                self.remove_demo_rows()
                self.seed()

        self.write_accounts_file(accounts_file)
        self.report(replaced, accounts_file)

    def describe(self, password):
        found = demo_users().count()
        self.stdout.write("Dry run. Nothing was changed.")
        self.stdout.write("")
        self.stdout.write("With --confirm this command would:")
        self.stdout.write(f"- create or refresh {len(STAFF)} staff and {len(self.member_names())} member accounts at @{DOMAIN}")
        self.stdout.write(f"- add the plans {', '.join(p[0] for p in PLANS.values())} and {INACTIVE_PLAN[0]} (inactive), if missing")
        self.stdout.write("- add DEMO- promo codes, member-only codes, payments in every status and method,")
        self.stdout.write("  pending Instapay and E-Wallet payments, check-ins, freezes, classes, bookings,")
        self.stdout.write("  a waitlist, workout plans, messages, logs, badges, to-do items and Send Log rows")
        self.stdout.write(f"- write {ACCOUNTS_FILE} with each account's email and role")
        self.stdout.write("")
        if found:
            self.stdout.write(f"{found} demo accounts exist. Their demo rows would be replaced, so nothing is duplicated.")
        self.stdout.write("No email is sent and no outside service is called.")
        self.stdout.write("Real accounts and their data are not changed.")
        if not password:
            self.stdout.write("DEMO_PASSWORD is not set. Set it before running with --confirm.")
        self.stdout.write("Run again with --confirm to do it.")

    def check_gitignore(self):
        path = Path(settings.BASE_DIR) / ".gitignore"
        lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        if ACCOUNTS_FILE not in {line.strip() for line in lines}:
            raise CommandError(f"Add {ACCOUNTS_FILE} to .gitignore first, so the account list is never committed.")

    @contextlib.contextmanager
    def safe_world(self):
        """No email, no outside service, and a clock that can replay past days."""
        from django.core.mail import mailers

        with contextlib.ExitStack() as stack:
            stack.enter_context(override_settings(MAILERS=QUIET_MAILERS))
            stack.enter_context(mock.patch("notifications.brevo.post", blocked))
            stack.enter_context(mock.patch("memberships.paymob.send_request", blocked))
            stack.enter_context(mock.patch("smtplib.SMTP", blocked))
            stack.enter_context(mock.patch("smtplib.SMTP_SSL", blocked))
            stack.enter_context(mock.patch("django.db.transaction.on_commit", run_now))
            stack.enter_context(mock.patch.object(timezone, "now", self.clock.now))
            if not isinstance(mailers.default, QuietBackend):
                raise CommandError("Could not switch email off, so nothing was done.")
            yield

    def mail(self, fail):
        """A fresh context each time: failing email when fail is True, else nothing."""
        return self.failing_mail() if fail else contextlib.nullcontext()

    @contextlib.contextmanager
    def failing_mail(self):
        logger = logging.getLogger("notifications.emails")
        was_disabled = logger.disabled
        logger.disabled = True
        try:
            with override_settings(MAILERS=FAILING_MAILERS):
                yield
        finally:
            logger.disabled = was_disabled

    # Clearing the old demo rows ---------------------------------------------

    def remove_demo_rows(self):
        users = demo_users()
        EmailLog.objects.filter(Q(member__in=users) | Q(to_email__iendswith="@" + DOMAIN)).delete()
        Payment.objects.filter(member__in=users).delete()
        PromoCode.objects.filter(member__in=users).delete()
        for promo in PromoCode.objects.filter(code__startswith=DEMO_CODE_PREFIX):
            real_uses = promo.payments.exclude(status=Payment.Status.FAILED).count()
            if promo.payments.exists():
                # Someone real used it: keep the row so their payment keeps its code.
                promo.used_count = real_uses
                promo.save(update_fields=["used_count"])
            else:
                promo.delete()
        Membership.objects.filter(member__in=users).delete()
        CheckIn.objects.filter(member__in=users).delete()
        Booking.objects.filter(member__in=users).delete()
        WaitlistEntry.objects.filter(member__in=users).delete()
        TrainerAssignment.objects.filter(member__in=users).delete()
        WorkoutPlan.objects.filter(member__in=users).delete()
        Message.objects.filter(member__in=users).delete()
        for model in (WeightLog, LiftLog, Badge, HealthResult, WeightEntry, TargetWeight):
            model.objects.filter(member__in=users).delete()
        TodoItem.objects.filter(owner__in=users).delete()

    # Building blocks ----------------------------------------------------------

    def member_names(self):
        return [row[0] for row in MEMBERS]

    def user(self, key, first, last, role, joined_days_ago, note=""):
        email = f"{key}@{DOMAIN}"
        user = User.objects.filter(email=email).first() or User(email=email)
        user.first_name = first
        user.last_name = last
        user.role = role
        user.is_active = True
        user.is_staff = False
        user.is_superuser = False
        user.phone = f"0100000{len(self.notes) + 1:04d}"
        user.date_joined = self.clock.moment(joined_days_ago, 9, 30) if joined_days_ago else self.clock.ago(240)
        user.set_password(self.password)
        user.save()
        self.notes[email] = (role, f"{first} {last}", note)
        return user

    def plan(self, key):
        return self.plans[key]

    def membership(self, member):
        return Membership.objects.get(member=member)

    def pay(self, member, plan, method, days_ago=None, *, hour=10, minutes_ago=None, promo="",
            renew=False, outcome="paid", at_desk=False, fail_email=False):
        """One payment, made the way the site makes it."""
        start = self.clock.ago(minutes_ago) if minutes_ago is not None else self.clock.moment(days_ago, hour)
        with self.clock.at(start), self.mail(fail_email):
            if at_desk:
                membership = Membership.objects.filter(member=member).first()
                return desk.take_payment(member, desk.end_date_text(membership), method, plan, promo)
            payment = payments.start_payment(member, plan, method, renewing=renew, promo_code=promo)
            Payment.objects.filter(pk=payment.pk).update(payment_date=start)

        if method in payments.TRANSFER_METHODS:
            with self.clock.at(start + timedelta(minutes=12)):
                TransferScreenshot.objects.create(
                    payment=payment,
                    image=screenshot_png(f"{payment.amount:,.0f} EGP to Nabd Gym"),
                    content_type="image/png",
                )
            if outcome == "waiting":
                return payment
            with self.clock.at(start + timedelta(hours=2)), self.mail(fail_email):
                return payments.decide(payment.pk, outcome == "paid")

        if method == Payment.PaymentMethod.ONLINE:
            Payment.objects.filter(pk=payment.pk).update(provider_reference=f"demo-{payment.pk}")
            with self.clock.at(start + timedelta(minutes=3)), self.mail(fail_email):
                if outcome == "paid":
                    return payments.mark_paid(payment)
                return payments.mark_failed(payment)
        return payment

    def freeze(self, member, days_ago, days):
        with self.clock.on(days_ago, 11):
            self.membership(member).freeze(days)

    def paused_days(self, member):
        membership = Membership.objects.filter(member=member).first()
        days = set()
        if membership:
            for pause in membership.pauses.all():
                day = pause.start_date
                while day <= pause.end_date:
                    days.add(day)
                    day += timedelta(days=1)
        return days

    def visits(self, member, from_days_ago, to_days_ago, per_week=4.0, daily=False):
        """Check-ins on the days the membership allowed. Never on a freeze day."""
        paused = self.paused_days(member)
        rows = []
        for days_ago in range(from_days_ago, to_days_ago - 1, -1):
            day = self.clock.today - timedelta(days=days_ago)
            if day in paused:
                continue
            if daily:
                going = day.weekday() != 4  # every day but Friday
            else:
                going = self.rng.random() < per_week / 7
            if not going:
                continue
            if days_ago == 0:
                moment = self.clock.ago(self.rng.randint(15, 240))
                if timezone.localtime(moment).date() != self.clock.today:
                    continue
            else:
                moment = self.clock.moment(days_ago, self.rng.choice([7, 8, 9, 13, 17, 18, 19, 20, 21]), self.rng.choice([0, 10, 25, 40, 55]))
            rows.append(CheckIn(member=member, recorded_by=self.rng.choice(self.desk_staff), checked_at=moment))
        CheckIn.objects.bulk_create(rows)

    def send_winback(self, member, days_ago, kind, fail=False):
        with self.clock.on(days_ago, 9):
            today = timezone.localdate()
            found = [c for c in winback.candidates(today) if c.member.pk == member.pk and c.kind == kind]
            if not found or not found[0].ready:
                self.skipped.append(f"win-back email for {member.email}")
                return None
            with self.mail(fail):
                return winback.send(found[0], today)

    def code(self, code, kind, value, created_days_ago, expires_in, max_uses, member=None):
        with self.clock.on(created_days_ago, 9):
            promo = PromoCode.objects.filter(code=code).first()
            if promo is None:
                promo = PromoCode(code=code, used_count=0)
            promo.discount_type = kind
            promo.discount_value = Decimal(value)
            promo.expiry_date = self.clock.today + timedelta(days=expires_in)
            promo.max_uses = max(max_uses, promo.used_count)
            promo.is_active = True
            promo.member = member
            promo.source = PromoCode.Source.ADMIN
            promo.full_clean()
            promo.save()
        return promo

    # The data -------------------------------------------------------------------

    def seed(self):
        if WinbackMessage.objects.filter(is_active=True).count() < 2:
            self.skipped.append("win-back emails (fewer than 2 active win-back messages)")

        self.make_plans()
        self.staff = {key: self.user(key, first, last, role, 320, note) for key, first, last, role, note in STAFF}
        self.desk_staff = [self.staff["nourhan.adel"], self.staff["mahmoud.saber"], self.staff["omar.fathy"]]
        self.make_trainers()
        self.make_codes()
        self.members = {}
        for key, first, last, joined, note in MEMBERS:
            self.members[key] = self.user(key, first, last, User.Role.MEMBER, joined, note)
        self.make_member_codes()
        self.member_stories()
        self.make_classes_and_bookings()
        self.make_training()
        self.make_health()
        self.make_todos()
        for member in self.members.values():
            award_badges(member)

    def make_plans(self):
        self.plans = {}
        for key, (name, days, price) in PLANS.items():
            plan, _ = MembershipPlan.objects.get_or_create(
                name=name, defaults={"duration_days": days, "price": Decimal(price), "is_active": True},
            )
            if not plan.is_active:
                raise CommandError(f'The plan "{name}" exists but is inactive. Make it active or rename it, then run again.')
            self.plans[key] = plan
        name, days, price = INACTIVE_PLAN
        MembershipPlan.objects.get_or_create(
            name=name, defaults={"duration_days": days, "price": Decimal(price), "is_active": False},
        )

    def make_trainers(self):
        for key, (specialty, bio) in PROFILES.items():
            TrainerProfile.objects.update_or_create(
                user=self.staff[key], defaults={"specialty": specialty, "bio": bio},
            )

    def make_codes(self):
        pct, fixed = PromoCode.DiscountType.PERCENTAGE, PromoCode.DiscountType.FIXED
        self.code("DEMO-SUMMER25", pct, "25", 280, -110, 200)
        self.code("DEMO-VIP30", pct, "30", 130, 60, 2)
        self.code("DEMO-FRIEND150", fixed, "150", 60, 100, 50)
        self.code("DEMO-WINTER20", pct, "20", 25, 40, 100)
        launch = self.code("DEMO-LAUNCH10", pct, "10", 300, 200, 100)
        launch.is_active = False
        launch.save(update_fields=["is_active"])

    def make_member_codes(self):
        pct, fixed = PromoCode.DiscountType.PERCENTAGE, PromoCode.DiscountType.FIXED
        for code in ("AHMED-LOYAL-200", "MALAK-BDAY-15"):
            if PromoCode.objects.filter(code=code).exists():
                raise CommandError(f"A real promo code named {code} exists. Rename it, then run again.")
        self.code("AHMED-LOYAL-200", fixed, "200", 10, 50, 1, member=self.members["ahmed.hassan"])
        self.code("MALAK-BDAY-15", pct, "15", 5, 25, 1, member=self.members["malak.osama"])

    def member_stories(self):
        m, P = self.members, Payment.PaymentMethod
        cash, card, bank = P.CASH, P.CARD, P.BANK_TRANSFER
        instapay, ewallet, online = P.INSTAPAY, P.EWALLET, P.ONLINE

        # Active, training most days.
        self.pay(m["ahmed.hassan"], self.plan("quarterly"), cash, 50, at_desk=True)
        self.pay(m["ahmed.hassan"], self.plan("quarterly"), card, 6, at_desk=True)
        self.visits(m["ahmed.hassan"], 50, 0, daily=True)

        # Renewed before the end, with a promo code, by card online.
        self.pay(m["mona.saleh"], self.plan("monthly"), instapay, 45)
        self.pay(m["mona.saleh"], self.plan("monthly"), online, 16, renew=True, promo="DEMO-WINTER20")
        self.visits(m["mona.saleh"], 45, 0, 4)

        # Annual by card online, with a past freeze.
        self.pay(m["mostafa.ibrahim"], self.plan("annual"), online, 120, promo="DEMO-VIP30")
        self.freeze(m["mostafa.ibrahim"], 60, 10)
        self.visits(m["mostafa.ibrahim"], 120, 0, 3.5)

        self.pay(m["nada.khaled"], self.plan("half"), ewallet, 70, promo="DEMO-VIP30")
        self.visits(m["nada.khaled"], 70, 0, 3)
        self.pay(m["hossam.tarek"], self.plan("monthly"), cash, 20, at_desk=True, promo="DEMO-FRIEND150")
        self.visits(m["hossam.tarek"], 20, 0, 4.5)
        self.pay(m["yasmin.nabil"], self.plan("student"), card, 8, at_desk=True)
        self.visits(m["yasmin.nabil"], 6, 0, 4)

        # Got a motivational email after a quiet first week, then came back.
        self.pay(m["amr.gamal"], self.plan("quarterly"), bank, 30, at_desk=True, promo="DEMO-FRIEND150")
        self.send_winback(m["amr.gamal"], 22, EmailLog.Kind.MOTIVATIONAL)
        self.visits(m["amr.gamal"], 20, 0, 5)

        self.pay(m["farida.samir"], self.plan("monthly"), instapay, 3, promo="DEMO-WINTER20")
        self.visits(m["farida.samir"], 3, 0, 5)
        # The invoice email for this desk payment failed.
        self.pay(m["ziad.ashraf"], self.plan("monthly"), cash, 1, at_desk=True, fail_email=True)
        self.visits(m["ziad.ashraf"], 1, 0, daily=True)
        self.pay(m["habiba.wael"], self.plan("quarterly"), online, 15, promo="DEMO-WINTER20")
        self.visits(m["habiba.wael"], 15, 0, 4)
        self.pay(m["ali.kamal"], self.plan("monthly"), cash, minutes_ago=95, at_desk=True)
        self.pay(m["rawan.saad"], self.plan("quarterly"), cash, 18, at_desk=True)
        self.visits(m["rawan.saad"], 18, 0, 5)

        # Ending within 7 days.
        self.pay(m["islam.reda"], self.plan("monthly"), cash, 26, at_desk=True)
        self.visits(m["islam.reda"], 26, 0, 3)
        self.pay(m["menna.sherif"], self.plan("quarterly"), online, 84)
        self.visits(m["menna.sherif"], 84, 0, 3)
        self.pay(m["tarek.fouad"], self.plan("monthly"), card, 29, at_desk=True)
        self.visits(m["tarek.fouad"], 29, 0, 2.5)

        # Frozen now.
        self.pay(m["laila.hamdy"], self.plan("quarterly"), cash, 40, at_desk=True)
        self.freeze(m["laila.hamdy"], 3, 14)
        self.visits(m["laila.hamdy"], 40, 0, 4)
        self.pay(m["sherif.emad"], self.plan("monthly"), instapay, 10)
        self.freeze(m["sherif.emad"], 1, 7)
        self.visits(m["sherif.emad"], 10, 0, 4)

        # Expired a long time ago: in the win-back list, ready for a renewal email.
        self.pay(m["reem.ayman"], self.plan("monthly"), cash, 260, at_desk=True, promo="DEMO-SUMMER25")
        self.visits(m["reem.ayman"], 260, 230, 3)
        self.pay(m["khaled.mohsen"], self.plan("quarterly"), cash, 150, at_desk=True)
        self.visits(m["khaled.mohsen"], 150, 60, 2.5)

        # Expired 10 days ago, then an Instapay transfer was rejected.
        self.pay(m["aya.magdy"], self.plan("monthly"), cash, 40, at_desk=True)
        self.visits(m["aya.magdy"], 40, 10, 3)
        self.pay(m["aya.magdy"], self.plan("monthly"), instapay, 5, outcome="failed")

        # Got a renewal code 40 days ago and never used it.
        self.pay(m["bassem.lotfy"], self.plan("monthly"), cash, 100, at_desk=True)
        self.visits(m["bassem.lotfy"], 100, 70, 3)
        self.send_winback(m["bassem.lotfy"], 40, EmailLog.Kind.RENEWAL)

        # Came back with her renewal code, expired again: the win-back list says she waits for a new code.
        self.pay(m["nour.elsayed"], self.plan("monthly"), instapay, 190, promo="DEMO-SUMMER25")
        self.visits(m["nour.elsayed"], 190, 160, 3)
        log = self.send_winback(m["nour.elsayed"], 130, EmailLog.Kind.RENEWAL)
        if log and log.promo_code_id:
            self.pay(m["nour.elsayed"], self.plan("monthly"), cash, 125, at_desk=True, promo=log.promo_code.code)
        self.visits(m["nour.elsayed"], 125, 95, 3)

        # Expired 35 days ago. The renewal email failed, so he is still ready for one.
        self.pay(m["hany.ragab"], self.plan("monthly"), cash, 65, at_desk=True)
        self.visits(m["hany.ragab"], 65, 35, 3)
        self.send_winback(m["hany.ragab"], 4, EmailLog.Kind.RENEWAL, fail=True)

        # Never started. Malak has a birthday code made for her only.
        self.pay(m["seif.hosny"], self.plan("monthly"), online, 12, outcome="failed")

        # Waiting for an admin to approve the transfer.
        self.pay(m["rana.zaki"], self.plan("monthly"), instapay, minutes_ago=190, outcome="waiting")
        self.pay(m["mohamed.galal"], self.plan("monthly"), cash, 25, at_desk=True)
        self.visits(m["mohamed.galal"], 25, 0, 4)
        self.pay(m["mohamed.galal"], self.plan("monthly"), ewallet, minutes_ago=70, renew=True, outcome="waiting")
        self.pay(m["esraa.fawzy"], self.plan("monthly"), cash, 45, at_desk=True)
        self.visits(m["esraa.fawzy"], 45, 15, 3)
        self.pay(m["esraa.fawzy"], self.plan("monthly"), ewallet, 1, hour=20, outcome="waiting")

        # Active but quiet. Dalia is ready for a motivational email, Adham already got one.
        self.pay(m["dalia.shawky"], self.plan("annual"), online, 200, promo="DEMO-SUMMER25")
        self.visits(m["dalia.shawky"], 200, 12, 3)
        self.pay(m["adham.nasser"], self.plan("half"), card, 90, at_desk=True)
        self.visits(m["adham.nasser"], 90, 11, 3)
        self.send_winback(m["adham.nasser"], 4, EmailLog.Kind.MOTIVATIONAL)

    def next_dates(self, gym_class, count, past):
        """The next (or last) dates this class runs, newest last."""
        dates = []
        step = -1 if past else 1
        day = self.clock.today + timedelta(days=step)
        while len(dates) < count:
            if GymClass.Day.values[day.weekday()] == gym_class.day:
                dates.append(day)
            day += timedelta(days=step)
        return sorted(dates)

    def book(self, member, gym_class, class_date, fail_email=False):
        from training.views import check_can_book, save_booking

        if class_date > self.clock.today:
            when = self.clock.ago(self.rng.randint(30, 600))
        else:
            when = self.clock.moment((self.clock.today - class_date).days + 3, 12, 0)
        membership = Membership.objects.filter(member=member).first()
        if membership is None or membership.start_date > timezone.localtime(when).date():
            return None
        with self.clock.at(when), self.mail(fail_email):
            try:
                check_can_book(member, gym_class, class_date)
            except ValidationError:
                return None
            return save_booking(member, gym_class, class_date)

    def make_classes_and_bookings(self):
        self.classes = {}
        for trainer_key, name, day, start, minutes, capacity in CLASSES:
            gym_class, _ = GymClass.objects.update_or_create(
                trainer=self.staff[trainer_key], name=name,
                defaults={"day": day, "class_time": start, "duration_minutes": minutes, "capacity": capacity},
            )
            self.classes[name] = gym_class

        members = list(self.members.values())
        first_booking = True
        for name, gym_class in self.classes.items():
            for class_date in self.next_dates(gym_class, 3, past=True):
                for member in self.rng.sample(members, k=min(len(members), self.rng.randint(5, 9))):
                    if Booking.objects.filter(gym_class=gym_class, class_date=class_date).count() >= gym_class.capacity:
                        break
                    self.book(member, gym_class, class_date)

            class_date = self.next_dates(gym_class, 1, past=False)[0]
            wanted = gym_class.capacity + 3 if name == FULL_CLASS else self.rng.randint(3, 6)
            for member in self.rng.sample(members, k=len(members)):
                if wanted <= 0:
                    break
                booked = Booking.objects.filter(gym_class=gym_class, class_date=class_date, status=Booking.Status.BOOKED).count()
                if booked < gym_class.capacity:
                    if self.book(member, gym_class, class_date, fail_email=first_booking):
                        first_booking = False
                        wanted -= 1
                elif name == FULL_CLASS:
                    from training.views import check_can_book

                    try:
                        check_can_book(member, gym_class, class_date)
                    except ValidationError:
                        continue
                    WaitlistEntry.objects.create(member=member, gym_class=gym_class, class_date=class_date)
                    wanted -= 1

        # One member cancelled a future booking.
        booking = (
            Booking.objects.filter(member__in=members, class_date__gt=self.clock.today)
            .exclude(gym_class__name=FULL_CLASS).order_by("id").first()
        )
        if booking:
            booking.status = Booking.Status.CANCELLED
            booking.cancelled_at = self.clock.ago(40)
            booking.save(update_fields=["status", "cancelled_at"])

    def make_training(self):
        m, s = self.members, self.staff
        teams = {
            "karim.abdelaziz": ["ahmed.hassan", "mostafa.ibrahim", "mohamed.galal", "rawan.saad"],
            "salma.hegazy": ["mona.saleh", "yasmin.nabil", "laila.hamdy"],
            "youssef.mansour": ["hossam.tarek", "amr.gamal", "adham.nasser", "habiba.wael"],
            "dina.farouk": ["nada.khaled", "farida.samir", "menna.sherif", "dalia.shawky"],
        }
        for trainer_key, member_keys in teams.items():
            for member_key in member_keys:
                member = m[member_key]
                start = Membership.objects.get(member=member).start_date
                with self.clock.on(max((self.clock.today - start).days - 1, 0), 12):
                    TrainerAssignment.objects.create(member=member, trainer=s[trainer_key])

        D = GymClass.Day
        plans = [
            ("ahmed.hassan", "karim.abdelaziz", "Strength block, weeks 1 to 6", "Add 2.5 kg when every set feels easy. Rest 2 to 3 minutes between heavy sets.", 40, [
                (D.SATURDAY, "Barbell Squat", 5, 5), (D.SATURDAY, "Barbell Bench Press - Medium Grip", 5, 5), (D.SATURDAY, "Plank", 3, 1),
                (D.MONDAY, "Barbell Deadlift", 3, 5), (D.MONDAY, "Dumbbell Shoulder Press", 4, 8), (D.MONDAY, "Pullups", 4, 6),
                (D.WEDNESDAY, "Barbell Squat", 4, 8), (D.WEDNESDAY, "Barbell Bench Press - Medium Grip", 4, 8),
            ]),
            ("mostafa.ibrahim", "karim.abdelaziz", "Upper and lower split", "Four days a week. Keep one rep in the tank on the last set.", 100, [
                (D.SUNDAY, "Barbell Bench Press - Medium Grip", 4, 6), (D.SUNDAY, "Pullups", 4, 8),
                (D.MONDAY, "Barbell Squat", 4, 6), (D.MONDAY, "Barbell Deadlift", 2, 5),
                (D.WEDNESDAY, "Dumbbell Shoulder Press", 4, 10), (D.THURSDAY, "Barbell Squat", 3, 10),
            ]),
            ("mona.saleh", "salma.hegazy", "Mobility and core", "Move slowly and breathe out on the hard part.", 30, [
                (D.SATURDAY, "Plank", 3, 1), (D.SATURDAY, "Bodyweight Squat", 3, 15), (D.TUESDAY, "Cat Stretch", 3, 10),
                (D.TUESDAY, "Childs Pose", 3, 5), (D.THURSDAY, "Glute Bridge", 3, 12),
            ]),
            ("hossam.tarek", "youssef.mansour", "Boxing conditioning", "Three rounds of skipping before every session.", 15, [
                (D.SUNDAY, "Air Bike", 5, 1), (D.SUNDAY, "Pushups", 4, 15), (D.TUESDAY, "Bodyweight Walking Lunge", 3, 20),
                (D.THURSDAY, "Plank", 4, 1), (D.THURSDAY, "Pushups", 3, 20),
            ]),
            ("adham.nasser", "youssef.mansour", "Back to training", "Start light. Two full-body days are enough for now.", 60, [
                (D.SATURDAY, "Barbell Squat", 3, 10), (D.SATURDAY, "Pushups", 3, 12), (D.TUESDAY, "Barbell Deadlift", 3, 8),
            ]),
            ("nada.khaled", "dina.farouk", "Pilates and strength", "Focus on control. Quality over speed.", 50, [
                (D.MONDAY, "Glute Bridge", 4, 12), (D.MONDAY, "Plank", 3, 1), (D.WEDNESDAY, "Dumbbell Shoulder Press", 3, 10),
                (D.WEDNESDAY, "Bodyweight Squat", 3, 15), (D.SATURDAY, "Cat Stretch", 2, 10),
            ]),
            ("menna.sherif", "dina.farouk", "Ladies strength, phase 2", "Use the 8 kg dumbbells this month.", 70, [
                (D.SUNDAY, "Barbell Squat", 3, 10), (D.SUNDAY, "Glute Bridge", 3, 12), (D.WEDNESDAY, "Dumbbell Shoulder Press", 3, 10),
            ]),
        ]
        for member_key, trainer_key, title, notes, days_ago, rows in plans:
            with self.clock.on(days_ago, 15):
                plan = WorkoutPlan.objects.create(member=m[member_key], trainer=s[trainer_key], title=title, notes=notes)
                for day, name, sets, reps in rows:
                    PlanExercise.objects.create(plan=plan, day=day, name=name, sets=sets, reps=reps)

        threads = [
            ("ahmed.hassan", "karim.abdelaziz", [
                (8, "member", "Coach, my lower back felt tight after deadlifts on Monday. Should I keep the same weight?"),
                (8, "trainer", "Keep the weight but film your next set and send it. Brace before you pull and keep the bar close."),
                (6, "member", "Sent it on WhatsApp. It felt much better with the belt."),
                (1, "member", "Hit 100 kg on the squat today for 5 reps."),
            ]),
            ("mona.saleh", "salma.hegazy", [
                (14, "trainer", "Welcome back, Mona. I added a mobility day on Tuesday to your plan."),
                (13, "member", "Thank you. Is the Saturday yoga class OK for beginners?"),
                (13, "trainer", "Yes, it is. Come 10 minutes early and I will set you up."),
            ]),
            ("hossam.tarek", "youssef.mansour", [
                (5, "member", "Can I join Boxing Basics on Thursday? It says full."),
                (5, "trainer", "Join the waitlist. People often cancel on the day, and the site gives you the spot."),
                (0, "member", "Done, I am on the waitlist. Thanks, coach."),
            ]),
            ("nada.khaled", "dina.farouk", [
                (20, "trainer", "Great progress on the bridges. Next week we add weight."),
                (19, "member", "Looking forward to it."),
            ]),
        ]
        for member_key, trainer_key, lines in threads:
            member, trainer = m[member_key], s[trainer_key]
            for index, (days_ago, who, body) in enumerate(lines):
                sender = member if who == "member" else trainer
                with self.clock.on(days_ago, 18, 5 + index * 7):
                    message = Message.objects.create(member=member, trainer=trainer, sender=sender, body=body)
                if days_ago > 2:
                    Message.objects.filter(pk=message.pk).update(read_at=message.sent_at + timedelta(hours=3))

        lifters = {
            "ahmed.hassan": (84.0, -0.25, {"Barbell Squat": 80, "Barbell Bench Press - Medium Grip": 65, "Barbell Deadlift": 100}),
            "mostafa.ibrahim": (91.5, -0.4, {"Barbell Squat": 110, "Barbell Bench Press - Medium Grip": 85, "Barbell Deadlift": 140}),
            "rawan.saad": (63.0, -0.2, {"Barbell Squat": 40, "Dumbbell Shoulder Press": 8}),
            "mona.saleh": (68.5, -0.3, {"Barbell Squat": 30}),
            "hossam.tarek": (79.0, -0.35, {"Barbell Bench Press - Medium Grip": 60}),
            "nada.khaled": (61.0, -0.15, {"Barbell Deadlift": 50, "Dumbbell Shoulder Press": 6}),
            "dalia.shawky": (72.0, -0.3, {"Barbell Squat": 35}),
        }
        for member_key, (start_kg, change, lifts) in lifters.items():
            member = m[member_key]
            last_visit = CheckIn.objects.filter(member=member).order_by("-checked_at").first()
            newest = timezone.localtime(last_visit.checked_at).date() if last_visit else self.clock.today
            for week in range(8):
                day = newest - timedelta(days=7 * (7 - week))
                with self.clock.at(timezone.make_aware(datetime.combine(day, time(20)))):
                    WeightLog.objects.create(member=member, weight_kg=Decimal(f"{start_kg + change * week:.1f}"), date=day)
                    for name, kg in lifts.items():
                        library = Exercise.objects.filter(name__iexact=name).first()
                        LiftLog.objects.create(
                            member=member, exercise=library.name if library else name, library_exercise=library,
                            weight_kg=Decimal(kg + 2.5 * (week // 2)), date=day,
                        )

    def make_health(self):
        m = self.members
        people = [
            ("ahmed.hassan", "MAN", 29, "178", "84.0", "MODERATE", "BUILD_MUSCLE", "86.0", 40),
            ("mona.saleh", "WOMAN", 34, "164", "68.5", "LIGHT", "LOSE_FAT", "62.0", 44),
            ("nada.khaled", "WOMAN", 27, "167", "61.0", "MODERATE", "MAINTAIN", "60.0", 60),
            ("hossam.tarek", "MAN", 24, "181", "79.0", "HARD", "BUILD_MUSCLE", "", 18),
            ("dalia.shawky", "WOMAN", 41, "160", "72.0", "LIGHT", "LOSE_FAT", "66.0", 150),
            ("yasmin.nabil", "WOMAN", 19, "158", "52.5", "MODERATE", "MAINTAIN", "", 5),
        ]
        for key, sex, age, height, weight, activity, goal, target, days_ago in people:
            member = m[key]
            for step, extra in ((days_ago, Decimal("1.5")), (max(days_ago // 3, 1), Decimal("0"))):
                with self.clock.on(step, 21):
                    result = HealthResult(
                        member=member, sex=sex, age=age, height_cm=Decimal(height),
                        weight_kg=Decimal(weight) + extra, activity=activity, goal=goal,
                    )
                    result.calculate()
                    result.save()
            if target:
                TargetWeight.objects.update_or_create(member=member, defaults={"target_kg": Decimal(target)})
                for index, days in enumerate(range(days_ago, -1, -5)):
                    day = self.clock.today - timedelta(days=days)
                    kg = Decimal(weight) + Decimal("1.5") - Decimal("0.2") * index
                    if goal == "BUILD_MUSCLE":
                        kg = Decimal(weight) - Decimal("1.0") + Decimal("0.15") * index
                    WeightEntry.objects.create(member=member, weight_kg=kg.quantize(Decimal("0.1")), date=day)

    def make_todos(self):
        s = self.staff
        rows = [
            ("karim.abdelaziz", "Write a new block for Ahmed", 2, False),
            ("karim.abdelaziz", "Check Mostafa's deadlift video", -1, False),
            ("karim.abdelaziz", "Order new collars for the squat racks", 6, False),
            ("karim.abdelaziz", "Plan for Rawan", 1, False),
            ("salma.hegazy", "Bring the yoga blocks back from storage", 0, False),
            ("salma.hegazy", "Call Laila about her freeze", -3, True),
            ("youssef.mansour", "Ask about a bigger room for Boxing Basics", 3, False),
            ("youssef.mansour", "New hand wraps for the class", -2, True),
            ("dina.farouk", "Update Menna's plan to phase 3", 5, False),
            ("dina.farouk", "Measure Dalia's progress", -4, False),
            ("omar.fathy", "Approve the waiting Instapay and E-Wallet transfers", 0, False),
            ("omar.fathy", "Prepare the January promo code", 7, False),
            ("omar.fathy", "Review the failed emails in the Send Log", 1, False),
            ("omar.fathy", "Pay the cleaning company", -5, True),
            ("rania.mostafa", "Renew the music license", 12, False),
            ("rania.mostafa", "Talk to Youssef about a second boxing class", -1, False),
        ]
        for key, title, in_days, done in rows:
            TodoItem.objects.create(
                owner=s[key], title=title, date=self.clock.today + timedelta(days=in_days), is_done=done,
            )

    # Output -------------------------------------------------------------------------

    def write_accounts_file(self, path):
        order = {User.Role.ADMIN: 0, User.Role.RECEPTIONIST: 1, User.Role.TRAINER: 2, User.Role.MEMBER: 3}
        rows = sorted(self.notes.items(), key=lambda item: (order[item[1][0]], item[0]))
        width = max(len(email) for email, _ in rows)
        lines = [
            "Nabd demo accounts. Do not commit this file.",
            "Every account uses the password you set in DEMO_PASSWORD when you ran seed_demo.",
            f"Made on {self.clock.today:%Y-%m-%d}. Dates in the demo data count from that day.",
            "",
            f"{'Email'.ljust(width)}  {'Role'.ljust(12)}  What to look at",
        ]
        for email, (role, name, note) in rows:
            lines.append(f"{email.ljust(width)}  {User.Role(role).label.ljust(12)}  {name}. {note}".rstrip())
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def report(self, replaced, accounts_file):
        self.stdout.write("Demo data refreshed." if replaced else "Demo data created.")
        for name, count in demo_counts().items():
            self.stdout.write(f"  {name}: {count}")
        self.stdout.write(f"Accounts are listed in {accounts_file}")
        self.stdout.write("No email was sent and no outside service was called.")
        for item in self.skipped:
            self.stdout.write(f"Skipped: {item}")


# (key, first name, last name, joined days ago, what to look at)
MEMBERS = [
    ("ahmed.hassan", "Ahmed", "Hassan", 58, "Quarterly, renewed early at the desk. Long streak, badges, plan, progress charts, health. Has a code made only for him"),
    ("mona.saleh", "Mona", "Saleh", 47, "Renewed early by card online with DEMO-WINTER20"),
    ("mostafa.ibrahim", "Mostafa", "Ibrahim", 122, "Annual paid online, with a past 10 day freeze"),
    ("nada.khaled", "Nada", "Khaled", 72, "Half-Year paid by E-Wallet"),
    ("hossam.tarek", "Hossam", "Tarek", 21, "Monthly with DEMO-FRIEND150. Messages with his trainer"),
    ("yasmin.nabil", "Yasmin", "Nabil", 9, "Student Monthly, paid by card at the desk"),
    ("amr.gamal", "Amr", "Gamal", 31, "Quarterly by bank transfer. Got a win-back email, then came back"),
    ("farida.samir", "Farida", "Samir", 4, "Monthly by Instapay, approved"),
    ("ziad.ashraf", "Ziad", "Ashraf", 2, "Paid yesterday. His invoice email failed (see Send Log)"),
    ("habiba.wael", "Habiba", "Wael", 16, "Quarterly paid online with DEMO-WINTER20"),
    ("ali.kamal", "Ali", "Kamal", 0, "Joined and paid at the desk today"),
    ("rawan.saad", "Rawan", "Saad", 19, "Active Quarterly. Her trainer has not written her a plan yet"),
    ("islam.reda", "Islam", "Reda", 27, "Membership ends within 7 days"),
    ("menna.sherif", "Menna", "Sherif", 85, "Membership ends within 7 days"),
    ("tarek.fouad", "Tarek", "Fouad", 30, "Membership ends tomorrow"),
    ("laila.hamdy", "Laila", "Hamdy", 41, "Frozen now for 14 days"),
    ("sherif.emad", "Sherif", "Emad", 11, "Frozen now for 7 days"),
    ("reem.ayman", "Reem", "Ayman", 262, "Expired months ago. Ready for a renewal email in the win-back list"),
    ("khaled.mohsen", "Khaled", "Mohsen", 152, "Expired 2 months ago. Ready for a renewal email"),
    ("aya.magdy", "Aya", "Magdy", 42, "Expired 10 days ago. Her Instapay transfer was rejected"),
    ("bassem.lotfy", "Bassem", "Lotfy", 102, "Expired. Got a renewal code and never used it"),
    ("nour.elsayed", "Nour", "Elsayed", 192, "Used her renewal code, expired again. Win-back says she waits for a new code"),
    ("hany.ragab", "Hany", "Ragab", 67, "Expired. His renewal email failed, so he is ready again"),
    ("malak.osama", "Malak", "Osama", 5, "Never started. Has a birthday code made only for her"),
    ("seif.hosny", "Seif", "Hosny", 12, "Never started. His card payment failed"),
    ("rana.zaki", "Rana", "Zaki", 0, "New member. Instapay transfer waiting for approval"),
    ("mohamed.galal", "Mohamed", "Galal", 26, "Renewal by E-Wallet waiting for approval"),
    ("esraa.fawzy", "Esraa", "Fawzy", 47, "Expired. E-Wallet transfer waiting for approval"),
    ("dalia.shawky", "Dalia", "Shawky", 202, "Annual, but no check-in for 12 days. Ready for a motivational email"),
    ("adham.nasser", "Adham", "Nasser", 92, "Half-Year, quiet. Got a motivational email 4 days ago"),
]
