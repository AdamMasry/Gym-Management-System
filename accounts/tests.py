from django.test import TestCase
from datetime import date, datetime, timedelta
from decimal import Decimal

from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from accounts.views import admin_context, month_bounds
from memberships.models import Membership, MembershipPlan, Payment, PromoCode

PASSWORD = "test-pass-12345"


class AdminDashboardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user(
            email="admin@nabd.test",
            password=PASSWORD,
            role=User.Role.ADMIN,
        )
        cls.plan = MembershipPlan.objects.create(
            name="Monthly",
            duration_days=30,
            price=Decimal("600.00"),
        )

    def make_member(self, email, first_name="", last_name=""):
        return User.objects.create_user(
            email=email,
            password=PASSWORD,
            role=User.Role.MEMBER,
            first_name=first_name,
            last_name=last_name,
        )

    def give_membership(self, member, end, frozen_until=None):
        today = timezone.localdate()
        return Membership.objects.create(
            member=member,
            plan=self.plan,
            start_date=today - timedelta(days=30),
            end_date=today + timedelta(days=end),
            frozen_until=(
                today + timedelta(days=frozen_until)
                if frozen_until is not None
                else None
            ),
        )

    def pay(self, membership, amount, when, discount="0.00", promo=None):
        return Payment.objects.create(
            member=membership.member,
            membership=membership,
            plan=self.plan,
            amount=Decimal(amount),
            discount_amount=Decimal(discount),
            promo_code=promo,
            payment_method=Payment.PaymentMethod.CASH,
            payment_date=when,
        )

    def admin_home(self):
        self.client.force_login(self.admin)
        return self.client.get(reverse("home"))

    def test_01_revenue_is_sum_of_this_months_payments(self):
        today = timezone.localdate()
        month_start, next_month_start = month_bounds(today)
        membership = self.give_membership(self.make_member("laila@nabd.test"), end=20)
        promo = PromoCode.objects.create(
            code="SAVE10",
            discount_type=PromoCode.DiscountType.PERCENTAGE,
            discount_value=Decimal("10.00"),
            expiry_date=today + timedelta(days=30),
            max_uses=10,
        )
        self.pay(membership, "600.00", month_start)
        self.pay(
            membership,
            "540.00",
            month_start + timedelta(hours=1),
            discount="60.00",
            promo=promo,
        )
        self.pay(membership, "600.00", timezone.now())
        self.pay(membership, "600.00", month_start - timedelta(minutes=1))

        stats = admin_context(today)["stats"]
        self.assertEqual(stats["revenue"], Decimal("1740.00"))
        self.assertEqual(stats["payments"], 3)

        response = self.admin_home()
        self.assertEqual(response.context["stats"]["revenue"], Decimal("1740.00"))
        self.assertContains(response, "1,740")

    def test_02_last_and_next_month_payments_are_not_counted(self):
        today = timezone.localdate()
        month_start, next_month_start = month_bounds(today)
        membership = self.give_membership(self.make_member("omar@nabd.test"), end=20)
        self.pay(membership, "600.00", month_start - timedelta(minutes=1))
        self.pay(membership, "600.00", month_start - timedelta(days=15))
        self.pay(membership, "600.00", next_month_start)
        self.pay(membership, "600.00", next_month_start + timedelta(days=3))
        self.pay(membership, "250.50", timezone.now())

        stats = admin_context(today)["stats"]
        self.assertEqual(stats["revenue"], Decimal("250.50"))
        self.assertEqual(stats["payments"], 1)

    def test_03_active_count_with_mixed_members(self):
        self.give_membership(self.make_member("active@nabd.test"), end=30)
        self.give_membership(
            self.make_member("unfrozen@nabd.test"), end=20, frozen_until=0
        )
        self.give_membership(
            self.make_member("frozen@nabd.test"), end=40, frozen_until=5
        )
        self.give_membership(self.make_member("expired@nabd.test"), end=-1)
        self.make_member("nomembership@nabd.test")
        self.give_membership(self.make_member("lastday@nabd.test"), end=0)
        moved = self.make_member("moved@nabd.test")
        self.give_membership(moved, end=30)
        moved.role = User.Role.TRAINER
        moved.save()

        stats = admin_context(timezone.localdate())["stats"]
        self.assertEqual(stats["active"], 3)
        self.assertEqual(stats["frozen"], 1)
        self.assertEqual(stats["members"], 6)

    def test_04_expiring_list_has_only_next_7_days_in_order(self):
        self.give_membership(self.make_member("gone@nabd.test", "Basma", "Nabil"), end=-1)
        self.give_membership(self.make_member("later@nabd.test", "Fady", "Samir"), end=8)
        self.give_membership(self.make_member("far@nabd.test", "Rana", "Adel"), end=30)
        self.give_membership(self.make_member("karim@nabd.test", "Karim", "Adel"), end=5)
        self.give_membership(self.make_member("hana@nabd.test", "Hana", "Mostafa"), end=2)
        self.give_membership(self.make_member("amr@nabd.test", "Amr", "Fathy"), end=2)
        self.give_membership(
            self.make_member("nour@nabd.test", "Nour", "El Sayed"),
            end=3,
            frozen_until=1,
        )

        context = admin_context(timezone.localdate())
        rows = context["expiring"]
        self.assertEqual(
            [m.member.email for m in rows],
            ["amr@nabd.test", "hana@nabd.test", "nour@nabd.test", "karim@nabd.test"],
        )
        self.assertEqual([m.days_left for m in rows], [2, 2, 3, 5])
        self.assertEqual(rows[2].status, Membership.Status.FROZEN)
        self.assertEqual(context["stats"]["ending"], 4)

    def test_05_ending_today_and_in_7_days_are_both_included(self):
        self.give_membership(self.make_member("tala@nabd.test", "Tala", "Hassan"), end=0)
        self.give_membership(self.make_member("seif@nabd.test", "Seif", "Ali"), end=7)
        self.give_membership(self.make_member("basma@nabd.test", "Basma", "Nabil"), end=-1)
        self.give_membership(self.make_member("fady@nabd.test", "Fady", "Samir"), end=8)

        response = self.admin_home()
        rows = response.context["expiring"]
        self.assertEqual(
            [m.member.email for m in rows],
            ["tala@nabd.test", "seif@nabd.test"],
        )
        self.assertEqual([m.days_left for m in rows], [0, 7])
        self.assertContains(response, "Tala Hassan")
        self.assertContains(response, "In 7 days")
        self.assertNotIn(
            "Basma Nabil",
            [m.member.get_full_name() for m in response.context["expiring"]],
        )
        self.assertNotIn(
            "Fady Samir",
            [m.member.get_full_name() for m in response.context["expiring"]],
        )

    def test_06_numbers_show_on_admin_home_page(self):
        membership = self.give_membership(
            self.make_member("laila@nabd.test", "Laila", "Hassan"), end=3
        )
        self.pay(membership, "1234.50", timezone.now())

        response = self.admin_home()
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Revenue This Month")
        self.assertContains(response, "1,234.50")
        self.assertContains(response, "1 payment since")
        self.assertContains(response, "Active Members")
        self.assertContains(response, "Ending in the Next 7 Days")
        self.assertContains(response, "Laila Hassan")
        self.assertContains(response, "In 3 days")
        self.assertEqual(response.context["stats"]["active"], 1)
        self.assertEqual(response.context["stats"]["ending"], 1)

    def test_07_member_and_trainer_do_not_see_dashboard(self):
        member = self.make_member("member@nabd.test")
        trainer = User.objects.create_user(
            email="coach@nabd.test",
            password=PASSWORD,
            role=User.Role.TRAINER,
        )
        for user in (member, trainer):
            self.client.force_login(user)
            response = self.client.get(reverse("home"))
            self.assertEqual(response.status_code, 200)
            self.assertNotIn("stats", response.context)
            self.assertNotContains(response, "Revenue This Month")
            self.assertNotContains(response, "Ending in the Next 7 Days")

    def test_08_page_works_with_no_data(self):
        response = self.admin_home()
        self.assertEqual(response.status_code, 200)
        stats = response.context["stats"]
        self.assertEqual(stats["revenue"], 0)
        self.assertEqual(stats["payments"], 0)
        self.assertEqual(stats["active"], 0)
        self.assertEqual(stats["frozen"], 0)
        self.assertEqual(stats["ending"], 0)
        self.assertEqual(stats["members"], 0)
        self.assertEqual(response.context["expiring"], [])
        self.assertContains(response, "No payments since")
        self.assertContains(response, "None frozen")
        self.assertContains(response, "No memberships end between today and")

    def test_09_month_bounds_handle_december(self):
        start, end = month_bounds(date(2026, 12, 10))
        self.assertEqual(start, timezone.make_aware(datetime(2026, 12, 1)))
        self.assertEqual(end, timezone.make_aware(datetime(2027, 1, 1)))
        self.assertEqual(timezone.localtime(start).hour, 0)
