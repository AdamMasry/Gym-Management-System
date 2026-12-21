"""Tests for the seed_demo command."""
import io
import os
import tempfile
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from unittest import mock

from django.core import mail
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import TodoItem, User
from memberships.management.commands import seed_demo
from memberships.models import CheckIn, Membership, MembershipPlan, Payment, PromoCode
from notifications.models import EmailLog, WinbackMessage
from training.models import Booking, GymClass, TrainerAssignment, WaitlistEntry

PASSWORD = "Demo-Pass-2026!"
FAST_HASHER = ["django.contrib.auth.hashers.MD5PasswordHasher"]
BREVO = {
    "default": {
        "BACKEND": "notifications.brevo.EmailBackend",
        "OPTIONS": {"api_key": "a-real-looking-key", "timeout": 5},
    },
}


def email(key):
    return f"{key}@{seed_demo.DOMAIN}"


def all_counts():
    """Every row in the tables the command writes to, demo or not."""
    from training.models import LiftLog, Message, TrainerAssignment, WeightLog, WorkoutPlan

    models = [User, Membership, Payment, PromoCode, CheckIn, MembershipPlan, GymClass, Booking,
              WaitlistEntry, TrainerAssignment, WorkoutPlan, Message, WeightLog, LiftLog, TodoItem, EmailLog]
    return {model.__name__: model.objects.count() for model in models}


class SeedMixin:
    @classmethod
    def seed(cls, folder, *args):
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"DEMO_PASSWORD": PASSWORD}):
            call_command("seed_demo", "--confirm", "--accounts-file", str(Path(folder) / "accounts.txt"), *args, stdout=out)
        return out.getvalue()


@override_settings(PASSWORD_HASHERS=FAST_HASHER)
class SafetyTests(SeedMixin, TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.accounts = Path(self.folder) / "accounts.txt"

    def test_without_confirm_it_only_describes(self):
        before = all_counts()
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"DEMO_PASSWORD": PASSWORD}):
            call_command("seed_demo", "--accounts-file", str(self.accounts), stdout=out)
        self.assertIn("Dry run. Nothing was changed.", out.getvalue())
        self.assertNotIn(PASSWORD, out.getvalue())
        self.assertEqual(all_counts(), before)
        self.assertFalse(self.accounts.exists())

    def test_without_demo_password_it_refuses(self):
        env = {key: value for key, value in os.environ.items() if key != "DEMO_PASSWORD"}
        with mock.patch.dict(os.environ, env, clear=True):
            with self.assertRaisesMessage(CommandError, "DEMO_PASSWORD is not set"):
                call_command("seed_demo", "--confirm", "--accounts-file", str(self.accounts), stdout=io.StringIO())
        self.assertFalse(seed_demo.demo_users().exists())
        self.assertFalse(self.accounts.exists())

    def test_a_weak_demo_password_is_refused_without_showing_it(self):
        with mock.patch.dict(os.environ, {"DEMO_PASSWORD": "short"}):
            with self.assertRaises(CommandError) as raised:
                call_command("seed_demo", "--confirm", "--accounts-file", str(self.accounts), stdout=io.StringIO())
        self.assertIn("password rules", str(raised.exception))
        self.assertNotIn("short", str(raised.exception).replace("too short", ""))
        self.assertFalse(seed_demo.demo_users().exists())

    def test_running_twice_gives_the_same_counts(self):
        self.seed(self.folder)
        first, first_demo = all_counts(), seed_demo.demo_counts()
        out = self.seed(self.folder)
        self.assertIn("Demo data refreshed.", out)
        self.assertEqual(all_counts(), first)
        self.assertEqual(seed_demo.demo_counts(), first_demo)

    @override_settings(MAILERS=BREVO)
    def test_it_sends_no_real_email_even_with_brevo_on(self):
        # Brevo and Paymob both go out through urllib.request.urlopen.
        with mock.patch("urllib.request.urlopen") as web, mock.patch("smtplib.SMTP") as smtp:
            out = self.seed(self.folder)
        web.assert_not_called()
        smtp.assert_not_called()
        self.assertEqual(mail.outbox, [])
        self.assertIn("No email was sent", out)
        logs = EmailLog.objects.all()
        self.assertTrue(logs.filter(status=EmailLog.Status.SENT).exists())
        self.assertTrue(logs.filter(status=EmailLog.Status.FAILED).exists())
        self.assertFalse(logs.exclude(to_email__endswith="@" + seed_demo.DOMAIN).exists())

    def test_real_accounts_and_their_data_are_not_touched(self):
        plan = MembershipPlan.objects.create(name="Real Plan", duration_days=30, price=Decimal("500.00"))
        real = User.objects.create_user(email="real@nabd.test", password=PASSWORD, role=User.Role.MEMBER, first_name="Real")
        today = timezone.localdate()
        membership = Membership.objects.create(
            member=real, plan=plan, start_date=today - timedelta(days=3), end_date=today + timedelta(days=27),
        )
        Payment.objects.create(member=real, membership=membership, plan=plan, amount=plan.price, payment_method="CASH")
        CheckIn.objects.create(member=real)
        before = (
            list(User.objects.filter(pk=real.pk).values()),
            list(Membership.objects.filter(member=real).values()),
            list(Payment.objects.filter(member=real).values()),
            CheckIn.objects.filter(member=real).count(),
        )
        self.seed(self.folder)
        self.seed(self.folder)
        after = (
            list(User.objects.filter(pk=real.pk).values()),
            list(Membership.objects.filter(member=real).values()),
            list(Payment.objects.filter(member=real).values()),
            CheckIn.objects.filter(member=real).count(),
        )
        self.assertEqual(after, before)
        self.assertFalse(EmailLog.objects.filter(member=real).exists())

    def test_accounts_file_lists_email_and_role_but_no_password(self):
        self.seed(self.folder)
        text = self.accounts.read_text(encoding="utf-8")
        self.assertIn(email("omar.fathy"), text)
        self.assertIn("Receptionist", text)
        self.assertIn("Trainer", text)
        self.assertIn("Member", text)
        self.assertNotIn(PASSWORD, text)

    def test_demo_accounts_cannot_belong_to_a_real_person(self):
        self.seed(self.folder)
        for user in seed_demo.demo_users():
            self.assertTrue(user.email.endswith(".invalid"))
            self.assertFalse(user.is_staff)
            self.assertTrue(user.check_password(PASSWORD))

    def test_the_account_list_is_ignored_by_git(self):
        lines = (Path(__file__).resolve().parent.parent / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertIn("demo_accounts.txt", [line.strip() for line in lines])


@override_settings(PASSWORD_HASHERS=FAST_HASHER)
class SeededPagesTests(SeedMixin, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.folder = tempfile.mkdtemp()
        cls.seed(cls.folder)

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        import shutil
        shutil.rmtree(cls.folder, ignore_errors=True)

    def login(self, key):
        user = User.objects.get(email=email(key))
        self.client.force_login(user)
        return user

    def assert_pages_open(self, key, urls):
        self.login(key)
        for url in urls:
            with self.subTest(account=key, url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)

    def test_every_role_has_accounts(self):
        users = seed_demo.demo_users()
        for role in User.Role.values:
            self.assertGreaterEqual(users.filter(role=role).count(), 2, role)

    def test_member_pages_open(self):
        for key in ("ahmed.hassan", "laila.hamdy", "reem.ayman", "malak.osama", "rana.zaki", "mona.saleh"):
            member = User.objects.get(email=email(key))
            urls = [
                reverse("home"), reverse("my_membership"), reverse("payment_history"), reverse("my_check_in"),
                reverse("my_bookings"), reverse("my_workout_plan"), reverse("my_progress"), reverse("health_home"),
                reverse("health_results"), reverse("health_weight"), reverse("class_schedule"), reverse("trainer_list"),
                reverse("profile_edit"), reverse("plan_list"), reverse("exercise_list"),
            ]
            paid = member.payments.filter(status=Payment.Status.PAID).first()
            if paid:
                urls.append(reverse("invoice_detail", args=[paid.pk]))
            membership = Membership.objects.filter(member=member).first()
            if membership is None or membership.status == Membership.Status.EXPIRED:
                urls.append(reverse("subscribe"))
            else:
                urls.append(reverse("freeze_membership"))
            if TrainerAssignment.objects.filter(member=member).exists():
                urls.append(reverse("my_messages"))
            self.assert_pages_open(key, urls)

    def test_trainer_pages_open(self):
        karim = User.objects.get(email=email("karim.abdelaziz"))
        ahmed = User.objects.get(email=email("ahmed.hassan"))
        self.assert_pages_open("karim.abdelaziz", [
            reverse("home"), reverse("my_members"), reverse("edit_my_profile"), reverse("class_schedule"),
            reverse("trainer_detail", args=[karim.trainer_profile.pk]), reverse("member_workout_plans", args=[ahmed.pk]),
            reverse("member_messages", args=[ahmed.pk]), reverse("health_member", args=[ahmed.pk]),
        ])
        self.assert_pages_open("ahmed.hassan", [reverse("my_messages")])

    def test_admin_pages_open(self):
        waiting = Payment.objects.filter(status=Payment.Status.PENDING, screenshot__isnull=False).first()
        self.assert_pages_open("omar.fathy", [
            reverse("home"), reverse("admin_panel"), reverse("user_list"), reverse("plan_list"),
            reverse("promo_code_list"), reverse("promo_code_list") + "?who=member", reverse("membership_list"),
            reverse("pending_payments"), reverse("payment_screenshot", args=[waiting.pk]),
            reverse("record_payment"), reverse("check_in"), reverse("assign_trainer"),
            reverse("exercise_list"), reverse("winback_list"), reverse("email_log"), reverse("winback_message_edit", args=[WinbackMessage.objects.first().pk]),
        ])
        self.assertRedirects(self.client.get(reverse("winback_messages")), reverse(
            "winback_message_edit", args=[WinbackMessage.objects.first().pk]))

    def test_receptionist_pages_open(self):
        self.assert_pages_open("nourhan.adel", [
            reverse("home"), reverse("membership_list"), reverse("check_in"), reverse("record_payment"),
        ])

    def test_membership_states(self):
        def status(key):
            return Membership.objects.get(member__email=email(key)).status

        self.assertEqual(status("ahmed.hassan"), Membership.Status.ACTIVE)
        self.assertEqual(status("laila.hamdy"), Membership.Status.FROZEN)
        self.assertEqual(status("reem.ayman"), Membership.Status.EXPIRED)
        self.assertFalse(Membership.objects.filter(member__email=email("malak.osama")).exists())
        ending = Membership.objects.get(member__email=email("tarek.fouad"))
        self.assertLessEqual((ending.end_date - timezone.localdate()).days, 7)
        self.assertEqual(Membership.objects.get(member__email=email("mona.saleh")).last_action, Membership.Action.RENEW)

    def test_payments_cover_every_method_and_status(self):
        demo = Payment.objects.filter(member__in=seed_demo.demo_users())
        for method in Payment.PaymentMethod.values:
            self.assertTrue(demo.filter(payment_method=method).exists(), method)
        for value in Payment.Status.values:
            self.assertTrue(demo.filter(status=value).exists(), value)
        waiting = demo.filter(status=Payment.Status.PENDING, screenshot__isnull=False)
        self.assertEqual(set(waiting.values_list("payment_method", flat=True)), {"INSTAPAY", "EWALLET"})

    def test_admin_dashboard_numbers(self):
        self.login("omar.fathy")
        stats = self.client.get(reverse("home")).context["stats"]
        self.assertGreaterEqual(stats["active"], 15)
        self.assertGreaterEqual(stats["frozen"], 2)
        self.assertGreaterEqual(stats["ending"], 3)
        self.assertEqual(stats["waiting"], 3)
        self.assertGreater(stats["revenue"], 0)

    def test_streaks_badges_and_calendar(self):
        self.login("ahmed.hassan")
        response = self.client.get(reverse("home"))
        self.assertGreaterEqual(response.context["cal"]["streak"], 10)
        ahmed = User.objects.get(email=email("ahmed.hassan"))
        self.assertGreaterEqual(ahmed.badges.count(), 4)

    def test_classes_bookings_and_waitlist(self):
        full = GymClass.objects.get(name=seed_demo.FULL_CLASS, trainer__email=email("youssef.mansour"))
        upcoming = Booking.objects.filter(gym_class=full, class_date__gt=timezone.localdate(), status=Booking.Status.BOOKED)
        self.assertEqual(upcoming.count(), full.capacity)
        self.assertTrue(WaitlistEntry.objects.filter(gym_class=full).exists())
        self.assertTrue(Booking.objects.filter(class_date__lt=timezone.localdate()).exists())
        self.assertTrue(Booking.objects.filter(status=Booking.Status.CANCELLED).exists())

    def test_emails_pages_have_data(self):
        demo = seed_demo.demo_users()
        logs = EmailLog.objects.filter(member__in=demo)
        for kind in EmailLog.Kind.values:
            self.assertTrue(logs.filter(kind=kind).exists(), kind)
        self.assertTrue(logs.filter(kind=EmailLog.Kind.INVOICE, attachment__endswith=".pdf").exists())
        self.assertTrue(PromoCode.objects.filter(member__in=demo, source=PromoCode.Source.WINBACK).exists())
        self.assertTrue(PromoCode.objects.filter(member__in=demo, source=PromoCode.Source.ADMIN).exists())

        self.login("omar.fathy")
        page = self.client.get(reverse("winback_list")).content.decode()
        self.assertIn("Reem", page)
        self.assertIn("Dalia", page)
        self.assertIn("Next code allowed", page)
        self.assertIn("Waiting for a check-in", page)

    def test_promo_codes_of_every_kind(self):
        codes = PromoCode.objects.filter(code__startswith=seed_demo.DEMO_CODE_PREFIX)
        today = timezone.localdate()
        self.assertTrue(codes.filter(discount_type=PromoCode.DiscountType.PERCENTAGE).exists())
        self.assertTrue(codes.filter(discount_type=PromoCode.DiscountType.FIXED).exists())
        self.assertTrue(codes.filter(expiry_date__lt=today).exists())
        self.assertTrue(codes.filter(is_active=False).exists())
        self.assertTrue(any(code.is_fully_used for code in codes))
