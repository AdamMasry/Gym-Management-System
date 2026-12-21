"""Win-back emails, promo code limits and editable messages (#45)."""
from datetime import datetime, time, timedelta
from decimal import Decimal
from io import StringIO

from django.core import mail
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from memberships.models import CheckIn, Membership, MembershipPlan, PromoCode

from . import winback
from .models import EmailLog, WinbackMessage


PASSWORD = "Test-Pass-12345"


class WinbackTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user(
            email="admin-wb@nabd.test", password=PASSWORD, role=User.Role.ADMIN,
        )
        cls.plan = MembershipPlan.objects.create(
            name="Monthly", duration_days=30, price=Decimal("600.00"),
        )

    def setUp(self):
        self.today = timezone.localdate()

    def member(self, email, first="Karim"):
        return User.objects.create_user(
            email=email, password=PASSWORD, role=User.Role.MEMBER, first_name=first,
        )

    def membership(self, member, start, end):
        return Membership.objects.create(
            member=member, plan=self.plan,
            start_date=self.today + timedelta(days=start),
            end_date=self.today + timedelta(days=end),
        )

    def check_in(self, member, days_ago):
        day = self.today - timedelta(days=days_ago)
        CheckIn.objects.create(
            member=member,
            checked_at=timezone.make_aware(datetime.combine(day, time(18, 0))),
        )

    def winback_code(self, member, days_ago):
        promo = PromoCode.objects.create(
            code=f"OLD-{member.pk}-{days_ago}", discount_type="PERCENTAGE",
            discount_value=Decimal("10"), expiry_date=self.today + timedelta(days=30),
            max_uses=1, member=member, source=PromoCode.Source.WINBACK,
        )
        PromoCode.objects.filter(pk=promo.pk).update(
            created_at=timezone.now() - timedelta(days=days_ago)
        )
        return promo

    def candidate(self, member, kind):
        for found in winback.candidates(self.today):
            if found.member == member and found.kind == kind:
                return found
        return None

    # Default messages

    def test_there_are_8_messages_to_start_with(self):
        self.assertEqual(WinbackMessage.objects.count(), 8)
        self.assertEqual(WinbackMessage.objects.filter(kind="MOTIVATIONAL").count(), 5)
        self.assertEqual(WinbackMessage.objects.filter(kind="RENEWAL").count(), 3)

    # Motivational

    def test_quiet_member_gets_a_motivational_email_without_a_code(self):
        omar = self.member("omar@nabd.test", "Omar")
        self.membership(omar, -40, 20)
        self.check_in(omar, 9)
        found = self.candidate(omar, EmailLog.Kind.MOTIVATIONAL)
        self.assertTrue(found.ready)
        self.assertEqual(found.days_quiet, 9)

        log = winback.send(found, self.today)
        self.assertEqual(log.status, EmailLog.Status.SENT)
        self.assertIsNone(log.promo_code)
        self.assertEqual(PromoCode.objects.count(), 0)
        self.assertIn("Hi Omar", mail.outbox[0].body)
        self.assertIn("9 days", mail.outbox[0].body)

    def test_member_who_checked_in_this_week_gets_nothing(self):
        omar = self.member("omar@nabd.test", "Omar")
        self.membership(omar, -40, 20)
        self.check_in(omar, 6)
        self.assertIsNone(self.candidate(omar, EmailLog.Kind.MOTIVATIONAL))

    def test_frozen_or_expired_members_get_no_motivational_email(self):
        frozen = self.member("frozen@nabd.test")
        membership = self.membership(frozen, -40, 20)
        membership.frozen_until = self.today + timedelta(days=5)
        membership.save()
        self.check_in(frozen, 20)
        self.assertIsNone(self.candidate(frozen, EmailLog.Kind.MOTIVATIONAL))

    def test_new_member_without_check_ins_counts_from_the_start_date(self):
        new = self.member("new@nabd.test")
        self.membership(new, -3, 27)
        self.assertIsNone(self.candidate(new, EmailLog.Kind.MOTIVATIONAL))
        late = self.member("late@nabd.test")
        self.membership(late, -8, 22)
        self.assertEqual(self.candidate(late, EmailLog.Kind.MOTIVATIONAL).days_quiet, 8)

    def test_second_motivational_email_only_after_a_new_check_in(self):
        omar = self.member("omar@nabd.test", "Omar")
        self.membership(omar, -60, 20)
        self.check_in(omar, 20)
        winback.send(self.candidate(omar, EmailLog.Kind.MOTIVATIONAL), self.today)
        EmailLog.objects.update(sent_at=timezone.now() - timedelta(days=12))

        waiting = self.candidate(omar, EmailLog.Kind.MOTIVATIONAL)
        self.assertFalse(waiting.ready)
        self.assertIn("Waiting for a check-in", waiting.reason)
        self.assertIsNone(winback.send(waiting, self.today))

        self.check_in(omar, 8)
        again = self.candidate(omar, EmailLog.Kind.MOTIVATIONAL)
        self.assertTrue(again.ready)

    # Renewal

    def test_renewal_email_30_days_after_expiry_with_a_member_only_code(self):
        karim = self.member("karim@nabd.test")
        self.membership(karim, -60, -30)
        found = self.candidate(karim, EmailLog.Kind.RENEWAL)
        self.assertTrue(found.ready)

        with self.settings(SITE_URL="https://nabd.example"):
            log = winback.send(found, self.today)
        promo = log.promo_code
        self.assertEqual(promo.member, karim)
        self.assertEqual(promo.source, PromoCode.Source.WINBACK)
        self.assertEqual(promo.discount_type, PromoCode.DiscountType.PERCENTAGE)
        self.assertEqual(promo.discount_value, Decimal("10"))
        self.assertEqual(promo.max_uses, 1)
        self.assertTrue(promo.code.startswith("BACK-KARIM-"))
        html = mail.outbox[0].alternatives[0].content
        self.assertIn(promo.code, mail.outbox[0].body)
        self.assertIn(f"https://nabd.example/membership/subscribe/?code={promo.code}", html)

    def test_no_renewal_email_before_30_days_or_after_renewing(self):
        early = self.member("early@nabd.test")
        self.membership(early, -40, -29)
        self.assertIsNone(self.candidate(early, EmailLog.Kind.RENEWAL))

        back = self.member("back@nabd.test")
        self.membership(back, -10, 20)
        self.assertIsNone(self.candidate(back, EmailLog.Kind.RENEWAL))

    def test_renewal_email_is_sent_once_per_expiry(self):
        karim = self.member("karim@nabd.test")
        self.membership(karim, -70, -35)
        winback.send(self.candidate(karim, EmailLog.Kind.RENEWAL), self.today)
        self.assertIsNone(self.candidate(karim, EmailLog.Kind.RENEWAL))

    def test_no_second_promo_code_within_6_months(self):
        karim = self.member("karim@nabd.test")
        self.membership(karim, -60, -30)
        self.winback_code(karim, 120)
        found = self.candidate(karim, EmailLog.Kind.RENEWAL)
        self.assertFalse(found.ready)
        self.assertIn("Next code allowed", found.reason)
        self.assertIsNone(winback.send(found, self.today))
        self.assertEqual(PromoCode.objects.filter(member=karim).count(), 1)
        self.assertEqual(len(mail.outbox), 0)

    def test_code_allowed_again_after_6_months(self):
        karim = self.member("karim@nabd.test")
        self.membership(karim, -60, -30)
        self.winback_code(karim, 190)
        self.assertTrue(self.candidate(karim, EmailLog.Kind.RENEWAL).ready)

    def test_no_third_code_in_12_months(self):
        karim = self.member("karim@nabd.test")
        self.membership(karim, -60, -30)
        self.winback_code(karim, 190)
        self.winback_code(karim, 360)
        found = self.candidate(karim, EmailLog.Kind.RENEWAL)
        self.assertFalse(found.ready)
        self.assertIn("2 codes", found.reason)

    def test_codes_an_admin_made_do_not_count(self):
        karim = self.member("karim@nabd.test")
        self.membership(karim, -60, -30)
        PromoCode.objects.create(
            code="GIFT", discount_type="FIXED", discount_value=Decimal("50"),
            expiry_date=self.today + timedelta(days=5), max_uses=1, member=karim,
        )
        self.assertTrue(self.candidate(karim, EmailLog.Kind.RENEWAL).ready)

    def test_failed_send_removes_the_code(self):
        from unittest import mock
        karim = self.member("karim@nabd.test")
        self.membership(karim, -60, -30)
        with mock.patch("django.core.mail.EmailMultiAlternatives.send", side_effect=OSError("down")), \
                self.assertLogs("notifications.emails", level="ERROR"):
            log = winback.send(self.candidate(karim, EmailLog.Kind.RENEWAL), self.today)
        self.assertEqual(log.status, EmailLog.Status.FAILED)
        self.assertFalse(PromoCode.objects.filter(member=karim).exists())

    # Messages

    def test_the_same_message_is_never_sent_twice_in_a_row(self):
        omar = self.member("omar@nabd.test", "Omar")
        self.membership(omar, -200, 20)
        sent = []
        for days_ago in (100, 80, 60, 40, 20, 8):
            self.check_in(omar, days_ago)
            found = self.candidate(omar, EmailLog.Kind.MOTIVATIONAL)
            log = winback.send(found, self.today)
            sent.append(log.message_id)
            EmailLog.objects.filter(pk=log.pk).update(sent_at=timezone.now() - timedelta(days=days_ago - 1))
        for first, second in zip(sent, sent[1:]):
            self.assertNotEqual(first, second)
        self.assertEqual(len(set(sent[:5])), 5)

    def test_only_one_active_message_is_not_repeated(self):
        WinbackMessage.objects.filter(kind="MOTIVATIONAL").exclude(order=1).update(is_active=False)
        omar = self.member("omar@nabd.test", "Omar")
        self.membership(omar, -60, 20)
        self.check_in(omar, 30)
        winback.send(self.candidate(omar, EmailLog.Kind.MOTIVATIONAL), self.today)
        EmailLog.objects.update(sent_at=timezone.now() - timedelta(days=20))
        self.check_in(omar, 10)
        found = self.candidate(omar, EmailLog.Kind.MOTIVATIONAL)
        self.assertFalse(found.ready)
        self.assertIn("No other active", found.reason)

    def test_turned_off_messages_are_not_sent(self):
        WinbackMessage.objects.filter(kind="RENEWAL").update(is_active=False)
        karim = self.member("karim@nabd.test")
        self.membership(karim, -60, -30)
        self.assertFalse(self.candidate(karim, EmailLog.Kind.RENEWAL).ready)

    def test_placeholders_are_filled(self):
        message = WinbackMessage.objects.create(
            kind="RENEWAL", subject="{first_name}, 10% off", order=0,
            body="Your {plan} ended on {ended_on}.\n\nUse {code} before {code_expires}.",
        )
        karim = self.member("karim@nabd.test")
        self.membership(karim, -60, -30)
        found = self.candidate(karim, EmailLog.Kind.RENEWAL)
        self.assertEqual(found.message, message)
        log = winback.send(found, self.today)
        self.assertEqual(log.subject, "Karim, 10% off")
        body = mail.outbox[0].body
        self.assertIn("Your Monthly ended on", body)
        self.assertIn(log.promo_code.code, body)
        self.assertNotIn("{", body)

    # Run, command and pages

    def test_run_sends_every_ready_email_and_logs_it(self):
        omar = self.member("omar@nabd.test", "Omar")
        self.membership(omar, -40, 20)
        self.check_in(omar, 9)
        karim = self.member("karim@nabd.test")
        self.membership(karim, -60, -30)
        self.assertEqual(winback.run(self.today), 2)
        self.assertEqual(EmailLog.objects.filter(status="SENT").count(), 2)
        self.assertEqual(winback.run(self.today), 0)

    def test_management_command(self):
        karim = self.member("karim@nabd.test")
        self.membership(karim, -60, -30)
        out = StringIO()
        call_command("send_winback_emails", stdout=out)
        self.assertIn("Sent 1 win-back email.", out.getvalue())

    def test_admin_page_lists_who_would_get_an_email(self):
        omar = self.member("omar@nabd.test", "Omar")
        self.membership(omar, -40, 20)
        self.check_in(omar, 9)
        reem = self.member("reem@nabd.test", "Reem")
        self.membership(reem, -60, -30)
        self.winback_code(reem, 30)
        self.client.force_login(self.admin)
        response = self.client.get(reverse("winback_list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "omar@nabd.test")
        self.assertContains(response, "reem@nabd.test")
        self.assertContains(response, "Next code allowed")
        self.assertEqual(response.context["ready_count"], 1)
        self.assertEqual(len(mail.outbox), 0)

    def test_send_now_for_one_member(self):
        omar = self.member("omar@nabd.test", "Omar")
        self.membership(omar, -40, 20)
        self.check_in(omar, 9)
        karim = self.member("karim@nabd.test")
        self.membership(karim, -60, -30)
        self.client.force_login(self.admin)
        response = self.client.post(reverse("winback_send"), {"member": omar.pk, "kind": "MOTIVATIONAL"})
        self.assertRedirects(response, reverse("winback_list") + "?sent=1")
        self.assertEqual([m.to for m in mail.outbox], [["omar@nabd.test"]])

    def test_send_all_now(self):
        omar = self.member("omar@nabd.test", "Omar")
        self.membership(omar, -40, 20)
        self.check_in(omar, 9)
        karim = self.member("karim@nabd.test")
        self.membership(karim, -60, -30)
        self.client.force_login(self.admin)
        response = self.client.post(reverse("winback_send"))
        self.assertRedirects(response, reverse("winback_list") + "?sent=2")
        self.assertEqual(len(mail.outbox), 2)

    def test_win_back_pages_are_for_admins_only(self):
        member = self.member("m@nabd.test")
        self.client.force_login(member)
        for name in ("winback_list", "winback_messages", "winback_message_create"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 403)
        self.assertEqual(self.client.post(reverse("winback_send")).status_code, 403)

    def test_admin_edits_a_message(self):
        message = WinbackMessage.objects.get(order=1)
        self.client.force_login(self.admin)
        response = self.client.get(reverse("winback_messages"))
        self.assertRedirects(response, reverse("winback_message_edit", args=[message.pk]))
        response = self.client.post(reverse("winback_message_edit", args=[message.pk]), {
            "kind": "MOTIVATIONAL", "subject": "The floor is quiet tonight",
            "body": "Hi {first_name}, come in after 9 PM.", "is_active": "on", "order": "1",
        })
        self.assertRedirects(response, reverse("winback_message_edit", args=[message.pk]))
        message.refresh_from_db()
        self.assertEqual(message.subject, "The floor is quiet tonight")

    def test_admin_adds_a_message_and_rules_are_checked(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse("winback_message_create"), {
            "kind": "RENEWAL", "subject": "No code here", "body": "Hi {first_name}.", "order": "9",
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn("body", response.context["form"].errors)
        response = self.client.post(reverse("winback_message_create"), {
            "kind": "MOTIVATIONAL", "subject": "With a code", "body": "Use {code}.", "order": "9",
        })
        self.assertIn("body", response.context["form"].errors)
        response = self.client.post(reverse("winback_message_create"), {
            "kind": "RENEWAL", "subject": "Ninth", "body": "Use {code} now.", "order": "9", "is_active": "on",
        })
        self.assertEqual(WinbackMessage.objects.count(), 9)