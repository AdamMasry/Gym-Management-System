"""Notification emails, the invoice PDF and the send log (#45)."""
from datetime import time, timedelta
from decimal import Decimal
from unittest import mock

from django.core import mail
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from memberships import payments
from memberships.models import Membership, MembershipPlan, Payment, PromoCode
from training.models import GymClass
from training.views import save_booking

from .invoice_pdf import invoice_pdf
from .models import EmailLog


PASSWORD = "Test-Pass-12345"


class EmailTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = User.objects.create_user(
            email="mona@nabd.test", password=PASSWORD, role=User.Role.MEMBER,
            first_name="Mona", last_name="Saleh",
        )
        cls.trainer = User.objects.create_user(
            email="youssef@nabd.test", password=PASSWORD, role=User.Role.TRAINER,
            first_name="Youssef", last_name="Adel",
        )
        cls.admin = User.objects.create_user(
            email="admin@nabd.test", password=PASSWORD, role=User.Role.ADMIN,
        )
        cls.plan = MembershipPlan.objects.create(
            name="3 Months", duration_days=90, price=Decimal("1500.00"),
        )

    def pay(self, method="CASH", promo_code=""):
        with self.captureOnCommitCallbacks(execute=True):
            return payments.start_payment(self.member, self.plan, method, promo_code=promo_code)

    def test_a_payment_sends_one_email_with_the_invoice_pdf(self):
        payment = self.pay()
        self.assertEqual(len(mail.outbox), 1)
        email = mail.outbox[0]
        self.assertEqual(email.to, ["mona@nabd.test"])
        self.assertEqual(email.subject, "Your Nabd receipt for 3 Months")
        self.assertEqual(len(email.attachments), 1)
        attachment = email.attachments[0]
        name, content, mimetype = attachment.filename, attachment.content, attachment.mimetype
        self.assertEqual(name, f"Nabd-invoice-{payment.invoice_number[:8]}.pdf")
        self.assertEqual(mimetype, "application/pdf")
        self.assertTrue(content.startswith(b"%PDF"))
        html = email.alternatives[0].content
        self.assertIn("Payment received", html)
        self.assertIn("1,500 EGP", html)

        log = EmailLog.objects.get()
        self.assertEqual(log.kind, EmailLog.Kind.INVOICE)
        self.assertEqual(log.status, EmailLog.Status.SENT)
        self.assertEqual(log.attachment, name)
        self.assertEqual(log.member, self.member)

    def test_invoice_email_shows_the_promo_code(self):
        PromoCode.objects.create(
            code="SPRING10", discount_type="PERCENTAGE", discount_value=Decimal("10"),
            expiry_date=timezone.localdate() + timedelta(days=5), max_uses=3,
        )
        self.pay(promo_code="SPRING10")
        text = mail.outbox[0].body
        self.assertIn("SPRING10", text)
        self.assertIn("1,350 EGP", text)

    def test_unpaid_online_payment_sends_nothing_until_paid(self):
        with self.settings(INSTAPAY_NUMBER="0100"):
            payment = self.pay(method="INSTAPAY")
        self.assertEqual(payment.status, Payment.Status.PENDING)
        self.assertEqual(len(mail.outbox), 0)

        with self.captureOnCommitCallbacks(execute=True):
            payments.mark_paid(payment)
        self.assertEqual(len(mail.outbox), 1)

        with self.captureOnCommitCallbacks(execute=True):
            payments.mark_paid(payment)
        self.assertEqual(len(mail.outbox), 1)

    def test_renewal_invoice_says_renewed(self):
        today = timezone.localdate()
        Membership.objects.create(
            member=self.member, plan=self.plan,
            start_date=today - timedelta(days=5), end_date=today + timedelta(days=20),
        )
        with self.captureOnCommitCallbacks(execute=True):
            payments.start_payment(self.member, self.plan, "CASH", renewing=True)
        self.assertIn("renewed", mail.outbox[0].body)

    def test_invoice_pdf_is_a_one_page_pdf(self):
        payment = self.pay()
        mail.outbox.clear()
        content = invoice_pdf(payment)
        self.assertTrue(content.startswith(b"%PDF"))
        self.assertIn(b"/Count 1", content)
        self.assertEqual(len(mail.outbox), 0)

    def test_freezing_sends_a_membership_email(self):
        today = timezone.localdate()
        membership = Membership.objects.create(
            member=self.member, plan=self.plan,
            start_date=today - timedelta(days=5), end_date=today + timedelta(days=20),
        )
        with self.captureOnCommitCallbacks(execute=True):
            membership.freeze(10)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("frozen", mail.outbox[0].subject)
        self.assertEqual(EmailLog.objects.get().kind, EmailLog.Kind.MEMBERSHIP)

    def test_refused_freeze_sends_nothing(self):
        today = timezone.localdate()
        membership = Membership.objects.create(
            member=self.member, plan=self.plan,
            start_date=today - timedelta(days=40), end_date=today - timedelta(days=1),
        )
        with self.captureOnCommitCallbacks(execute=True):
            with self.assertRaises(Exception):
                membership.freeze(5)
        self.assertEqual(len(mail.outbox), 0)

    def test_booking_sends_a_confirmation(self):
        today = timezone.localdate()
        Membership.objects.create(
            member=self.member, plan=self.plan,
            start_date=today, end_date=today + timedelta(days=30),
        )
        class_date = today + timedelta(days=3)
        gym_class = GymClass.objects.create(
            trainer=self.trainer, name="HIIT Burn", day=GymClass.Day.values[class_date.weekday()],
            class_time=time(19, 0), duration_minutes=45, capacity=14,
        )
        with self.captureOnCommitCallbacks(execute=True):
            save_booking(self.member, gym_class, class_date)
        self.assertEqual(len(mail.outbox), 1)
        email = mail.outbox[0]
        self.assertEqual(email.subject, "You are booked for HIIT Burn")
        self.assertIn("Youssef Adel", email.body)
        self.assertIn("19:00", email.body)
        self.assertEqual(EmailLog.objects.get().kind, EmailLog.Kind.BOOKING)

    def test_booking_page_sends_a_confirmation(self):
        today = timezone.localdate()
        Membership.objects.create(
            member=self.member, plan=self.plan,
            start_date=today, end_date=today + timedelta(days=30),
        )
        class_date = today + timedelta(days=2)
        gym_class = GymClass.objects.create(
            trainer=self.trainer, name="Morning Yoga", day=GymClass.Day.values[class_date.weekday()],
            class_time=time(9, 0), duration_minutes=60, capacity=10,
        )
        self.client.force_login(self.member)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("book_class", args=[gym_class.pk]), {"class_date": class_date.isoformat()})
        self.assertEqual([m.subject for m in mail.outbox], ["You are booked for Morning Yoga"])

    def test_a_failed_send_is_logged_and_does_not_break_the_payment(self):
        with mock.patch(
            "django.core.mail.EmailMultiAlternatives.send",
            side_effect=OSError("Mail server down"),
        ), self.assertLogs("notifications.emails", level="ERROR"):
            payment = self.pay()
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.PAID)
        log = EmailLog.objects.get()
        self.assertEqual(log.status, EmailLog.Status.FAILED)
        self.assertIn("Mail server down", log.error)

    def test_emails_have_text_and_html(self):
        self.pay()
        email = mail.outbox[0]
        self.assertIn("Payment received", email.body)
        self.assertEqual(email.alternatives[0].mimetype, "text/html")
        self.assertIn("images/email-pulse.png", email.alternatives[0].content)
        self.assertIn("http", email.alternatives[0].content)

    def test_send_log_page(self):
        self.pay()
        EmailLog.objects.create(
            member=self.member, to_email=self.member.email, kind=EmailLog.Kind.BOOKING,
            subject="You are booked for HIIT Burn", status=EmailLog.Status.FAILED, error="Mailbox full",
        )
        self.client.force_login(self.admin)
        response = self.client.get(reverse("email_log"))
        self.assertContains(response, "Your Nabd receipt for 3 Months")
        self.assertContains(response, "Mailbox full")
        response = self.client.get(reverse("email_log") + "?type=FAILED")
        self.assertEqual(len(response.context["page"].object_list), 1)
        response = self.client.get(reverse("email_log") + "?type=INVOICE")
        self.assertEqual(response.context["page"].object_list[0].kind, "INVOICE")

    def test_send_log_is_for_admins_only(self):
        self.client.force_login(self.member)
        self.assertEqual(self.client.get(reverse("email_log")).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("email_log")).status_code, 302)