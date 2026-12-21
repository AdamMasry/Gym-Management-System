"""Subscribe, renew and freeze (#8): dates, refusals and the member pages."""
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from memberships.models import Membership, MembershipPlan, Payment, PromoCode


PASSWORD = "Test-Pass-12345"


class MembershipActionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = User.objects.create_user(
            email="actions@nabd.test",
            password=PASSWORD,
            role=User.Role.MEMBER,
            first_name="Mona",
            last_name="Saleh",
        )
        cls.monthly = MembershipPlan.objects.create(
            name="Monthly",
            duration_days=30,
            price=Decimal("600.00"),
        )
        cls.quarter = MembershipPlan.objects.create(
            name="3 Months",
            duration_days=90,
            price=Decimal("1500.00"),
        )

    def setUp(self):
        self.today = timezone.localdate()

    def give(self, start, end, plan=None, **extra):
        return Membership.objects.create(
            member=self.member,
            plan=plan or self.monthly,
            start_date=self.today + timedelta(days=start),
            end_date=self.today + timedelta(days=end),
            **extra,
        )

    # Model rules

    def test_subscribe_starts_today_and_lasts_the_plan(self):
        membership = Membership.subscribe(self.member, self.quarter)
        self.assertEqual(membership.start_date, self.today)
        self.assertEqual(membership.end_date, self.today + timedelta(days=90))
        self.assertEqual(membership.status, Membership.Status.ACTIVE)
        self.assertEqual(membership.last_action, Membership.Action.SUBSCRIBE)
        self.assertIsNone(membership.frozen_until)

    def test_subscribe_refuses_a_current_or_frozen_membership(self):
        membership = self.give(-5, 25)
        with self.assertRaisesMessage(ValidationError, "Renew it instead"):
            Membership.subscribe(self.member, self.quarter)

        membership.frozen_until = self.today + timedelta(days=3)
        membership.save()
        with self.assertRaises(ValidationError):
            Membership.subscribe(self.member, self.quarter)

        membership.refresh_from_db()
        self.assertEqual(membership.plan, self.monthly)

    def test_subscribe_after_expiry_reuses_the_row_and_switches_plan(self):
        old = self.give(-40, -10, frozen_until=self.today - timedelta(days=20))
        membership = Membership.subscribe(self.member, self.quarter)
        self.assertEqual(membership.pk, old.pk)
        self.assertEqual(membership.plan, self.quarter)
        self.assertEqual(membership.start_date, self.today)
        self.assertIsNone(membership.frozen_until)
        self.assertEqual(Membership.objects.filter(member=self.member).count(), 1)

    def test_renew_active_adds_the_plan_to_the_end_date(self):
        membership = self.give(-10, 20)
        membership.renew()
        membership.refresh_from_db()
        self.assertEqual(membership.start_date, self.today - timedelta(days=10))
        self.assertEqual(membership.end_date, self.today + timedelta(days=50))
        self.assertEqual(membership.last_action, Membership.Action.RENEW)

    def test_renew_on_the_last_day_still_extends(self):
        membership = self.give(-30, 0)
        self.assertEqual(membership.status, Membership.Status.ACTIVE)
        membership.renew()
        self.assertEqual(membership.end_date, self.today + timedelta(days=30))
        self.assertEqual(membership.start_date, self.today - timedelta(days=30))

    def test_renew_expired_restarts_from_today(self):
        membership = self.give(-60, -5, frozen_until=self.today - timedelta(days=40))
        membership.renew()
        membership.refresh_from_db()
        self.assertEqual(membership.start_date, self.today)
        self.assertEqual(membership.end_date, self.today + timedelta(days=30))
        self.assertIsNone(membership.frozen_until)
        self.assertEqual(membership.status, Membership.Status.ACTIVE)

    def test_frozen_membership_can_be_renewed_once(self):
        membership = self.give(-5, 25)
        membership.freeze(10)
        membership.renew()
        self.assertEqual(membership.end_date, self.today + timedelta(days=65))
        with self.assertRaisesMessage(ValidationError, "already renewed"):
            membership.renew()
        membership.refresh_from_db()
        self.assertEqual(membership.end_date, self.today + timedelta(days=65))

    def test_freeze_moves_end_date_and_sets_status(self):
        membership = self.give(-5, 25)
        membership.freeze(7)
        membership.refresh_from_db()
        self.assertEqual(membership.frozen_until, self.today + timedelta(days=7))
        self.assertEqual(membership.end_date, self.today + timedelta(days=32))
        self.assertEqual(membership.status, Membership.Status.FROZEN)
        self.assertEqual(membership.last_action, Membership.Action.FREEZE)

    def test_freeze_ends_on_the_frozen_until_day(self):
        membership = self.give(-20, 10, frozen_until=self.today)
        self.assertEqual(membership.status, Membership.Status.ACTIVE)
        membership.frozen_until = self.today + timedelta(days=1)
        self.assertEqual(membership.status, Membership.Status.FROZEN)

    def test_freeze_day_limits(self):
        membership = self.give(-5, 25)
        for days in (0, -1, Membership.MAX_FREEZE_DAYS + 1):
            with self.assertRaises(ValidationError):
                membership.freeze(days)
        membership.refresh_from_db()
        self.assertIsNone(membership.frozen_until)
        self.assertEqual(membership.end_date, self.today + timedelta(days=25))

        membership.freeze(Membership.MAX_FREEZE_DAYS)
        self.assertEqual(
            membership.end_date,
            self.today + timedelta(days=25 + Membership.MAX_FREEZE_DAYS),
        )

    def test_cannot_freeze_twice_or_when_expired(self):
        membership = self.give(-5, 25)
        membership.freeze(5)
        with self.assertRaisesMessage(ValidationError, "already frozen"):
            membership.freeze(5)

        expired = Membership.objects.create(
            member=User.objects.create_user(
                email="expired-freeze@nabd.test",
                password=PASSWORD,
                role=User.Role.MEMBER,
            ),
            plan=self.quarter,
            start_date=self.today - timedelta(days=40),
            end_date=self.today - timedelta(days=1),
        )
        with self.assertRaisesMessage(ValidationError, "cannot be frozen"):
            expired.freeze(5)

    # Member pages

    def test_subscribe_page_with_cash_starts_the_membership(self):
        self.client.force_login(self.member)
        response = self.client.post(
            reverse("subscribe"),
            {"plan": self.quarter.pk, "payment_method": "CASH"},
        )
        self.assertRedirects(response, reverse("my_membership"))
        membership = Membership.objects.get(member=self.member)
        self.assertEqual(membership.plan, self.quarter)
        payment = Payment.objects.get(member=self.member)
        self.assertEqual(payment.status, Payment.Status.PAID)
        self.assertEqual(payment.amount, Decimal("1500.00"))
        self.assertEqual(payment.membership, membership)

    def test_subscribe_page_with_a_promo_code_saves_the_discount(self):
        promo = PromoCode.objects.create(
            code="SPRING10",
            discount_type=PromoCode.DiscountType.PERCENTAGE,
            discount_value=Decimal("10"),
            expiry_date=self.today + timedelta(days=10),
            max_uses=5,
        )
        self.client.force_login(self.member)
        self.client.post(
            reverse("subscribe"),
            {
                "plan": self.monthly.pk,
                "payment_method": "CASH",
                "promo_code": " spring10 ",
            },
        )
        payment = Payment.objects.get(member=self.member)
        self.assertEqual(payment.promo_code, promo)
        self.assertEqual(payment.discount_amount, Decimal("60.00"))
        self.assertEqual(payment.amount, Decimal("540.00"))
        promo.refresh_from_db()
        self.assertEqual(promo.used_count, 1)

    def test_subscribe_page_shows_promo_errors_and_charges_nothing(self):
        self.client.force_login(self.member)
        response = self.client.post(
            reverse("subscribe"),
            {"plan": self.monthly.pk, "payment_method": "CASH", "promo_code": "NOPE"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("promo_code", response.context["form"].errors)
        self.assertFalse(Payment.objects.exists())
        self.assertFalse(Membership.objects.exists())

    def test_subscribe_page_refuses_a_member_who_already_has_one(self):
        self.give(-5, 25)
        self.client.force_login(self.member)
        response = self.client.post(
            reverse("subscribe"),
            {"plan": self.quarter.pk, "payment_method": "CASH"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Renew it instead")
        self.assertFalse(Payment.objects.exists())

    def test_renew_page_extends_and_records_payment(self):
        membership = self.give(-5, 25)
        self.client.force_login(self.member)
        response = self.client.post(
            reverse("renew_membership"), {"payment_method": "CARD"}
        )
        self.assertRedirects(response, reverse("my_membership"))
        membership.refresh_from_db()
        self.assertEqual(membership.end_date, self.today + timedelta(days=55))
        payment = Payment.objects.get(member=self.member)
        self.assertEqual(payment.membership, membership)
        self.assertEqual(payment.amount, self.monthly.price)
        self.assertEqual(payment.status, Payment.Status.PAID)

    def test_renew_page_without_membership_is_404(self):
        self.client.force_login(self.member)
        response = self.client.post(
            reverse("renew_membership"), {"payment_method": "CASH"}
        )
        self.assertEqual(response.status_code, 404)

    def test_renew_page_needs_post(self):
        self.give(-5, 25)
        self.client.force_login(self.member)
        response = self.client.get(reverse("renew_membership"))
        self.assertEqual(response.status_code, 405)

    def test_renew_page_with_bad_method_changes_nothing(self):
        membership = self.give(-5, 25)
        self.client.force_login(self.member)
        response = self.client.post(
            reverse("renew_membership"), {"payment_method": "BITCOIN"}
        )
        self.assertEqual(response.status_code, 200)
        membership.refresh_from_db()
        self.assertEqual(membership.end_date, self.today + timedelta(days=25))
        self.assertFalse(Payment.objects.exists())

    def test_renew_page_twice_while_frozen_shows_message(self):
        membership = self.give(-5, 25)
        membership.freeze(10)
        self.client.force_login(self.member)
        self.client.post(reverse("renew_membership"), {"payment_method": "CASH"})
        response = self.client.post(
            reverse("renew_membership"), {"payment_method": "CASH"}
        )
        self.assertContains(response, "already renewed")
        self.assertEqual(Payment.objects.filter(member=self.member).count(), 1)

    def test_freeze_page(self):
        membership = self.give(-5, 25)
        self.client.force_login(self.member)
        response = self.client.get(reverse("freeze_membership"))
        self.assertContains(response, "Freeze Membership")

        response = self.client.post(reverse("freeze_membership"), {"days": "14"})
        self.assertRedirects(response, reverse("my_membership"))
        membership.refresh_from_db()
        self.assertEqual(membership.frozen_until, self.today + timedelta(days=14))
        self.assertEqual(membership.end_date, self.today + timedelta(days=39))

    def test_freeze_page_rejects_bad_days(self):
        membership = self.give(-5, 25)
        self.client.force_login(self.member)
        for days in ("0", "31", "abc", ""):
            response = self.client.post(reverse("freeze_membership"), {"days": days})
            self.assertEqual(response.status_code, 200)
            self.assertIn("days", response.context["form"].errors)
        membership.refresh_from_db()
        self.assertIsNone(membership.frozen_until)

    def test_freeze_page_shows_model_refusal(self):
        self.give(-40, -1)
        self.client.force_login(self.member)
        response = self.client.post(reverse("freeze_membership"), {"days": "5"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "cannot be frozen")

    def test_freeze_page_without_membership_is_404(self):
        self.client.force_login(self.member)
        response = self.client.get(reverse("freeze_membership"))
        self.assertEqual(response.status_code, 404)

    def test_my_membership_shows_days_and_actions(self):
        self.give(-10, 20)
        self.client.force_login(self.member)
        response = self.client.get(reverse("my_membership"))
        self.assertEqual(response.context["used_days"], 10)
        self.assertEqual(response.context["days_left"], 20)
        self.assertEqual(response.context["total_days"], 30)
        self.assertEqual(response.context["used_percent"], 33)
        self.assertContains(response, reverse("freeze_membership"))
        self.assertNotContains(response, "Choose Another Plan")

    def test_my_membership_expired_offers_another_plan(self):
        self.give(-40, -10)
        self.client.force_login(self.member)
        response = self.client.get(reverse("my_membership"))
        self.assertEqual(response.context["days_left"], 0)
        self.assertContains(response, "Choose Another Plan")
        self.assertNotContains(response, reverse("freeze_membership"))

    def test_my_membership_frozen_shows_until_date(self):
        membership = self.give(-5, 25)
        membership.freeze(3)
        self.client.force_login(self.member)
        response = self.client.get(reverse("my_membership"))
        self.assertContains(response, "Frozen until")
        self.assertNotContains(response, reverse("freeze_membership"))