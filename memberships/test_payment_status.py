from datetime import datetime, timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from accounts.views import admin_context
from memberships import desk
from memberships.models import Membership, MembershipPlan, Payment, PromoCode
from memberships.payments import (
    create_payment,
    mark_failed,
    mark_paid,
)


PASSWORD = "Test-Pass-12345"


class PaymentStatusTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = User.objects.create_user(
            email="status@nabd.test",
            password=PASSWORD,
            role=User.Role.MEMBER,
        )
        cls.plan = MembershipPlan.objects.create(
            name="Status Plan",
            duration_days=30,
            price=Decimal("500.00"),
        )

    def pending_payment(self, **changes):
        data = {
            "member": self.member,
            "plan": self.plan,
            "amount": self.plan.price,
            "payment_method": Payment.PaymentMethod.CARD,
            "status": Payment.Status.PENDING,
        }
        data.update(changes)
        payment = Payment(**data)
        payment.full_clean()
        payment.save()
        return payment

    def test_mark_paid_creates_membership_and_is_idempotent(self):
        payment = self.pending_payment()

        paid = mark_paid(payment)
        paid_again = mark_paid(paid)

        membership = Membership.objects.get(member=self.member)
        self.assertEqual(paid.status, Payment.Status.PAID)
        self.assertEqual(paid.membership, membership)
        self.assertEqual(paid_again.status, Payment.Status.PAID)
        self.assertEqual(
            Membership.objects.filter(member=self.member).count(),
            1,
        )

    def test_mark_paid_renewal_adds_days_once(self):
        today = timezone.localdate()
        membership = Membership.objects.create(
            member=self.member,
            plan=self.plan,
            start_date=today - timedelta(days=5),
            end_date=today + timedelta(days=20),
        )
        payment = self.pending_payment(membership=membership)

        paid = mark_paid(payment)
        mark_paid(paid)
        membership.refresh_from_db()

        self.assertEqual(
            membership.end_date,
            today + timedelta(days=50),
        )

    def test_mark_failed_and_failed_paid_promo_lifecycle(self):
        promo = PromoCode.objects.create(
            code="STATUS",
            discount_type=PromoCode.DiscountType.PERCENTAGE,
            discount_value=Decimal("20"),
            expiry_date=timezone.localdate() + timedelta(days=30),
            max_uses=3,
        )
        payment = create_payment(
            self.member,
            self.plan,
            Payment.PaymentMethod.CARD,
            promo_code="STATUS",
        )

        failed = mark_failed(payment)
        mark_failed(failed)
        promo.refresh_from_db()
        self.assertEqual(promo.used_count, 0)
        self.assertFalse(Membership.objects.filter(member=self.member).exists())

        paid = mark_paid(failed)
        promo.refresh_from_db()
        self.assertEqual(promo.used_count, 1)
        self.assertEqual(paid.status, Payment.Status.PAID)

    def test_changed_plan_price_does_not_change_pending_amount(self):
        payment = self.pending_payment()
        self.plan.price = Decimal("600.00")
        self.plan.save()

        paid = mark_paid(payment)

        self.assertEqual(paid.amount, Decimal("500.00"))
        self.assertEqual(paid.status, Payment.Status.PAID)

    def test_mark_failed_does_not_change_paid_payment(self):
        payment = self.pending_payment(status=Payment.Status.PAID)
        paid = mark_paid(payment)

        failed = mark_failed(paid)

        self.assertEqual(failed.status, Payment.Status.PAID)

    def test_desk_payment_is_paid_for_every_method(self):
        methods = (
            Payment.PaymentMethod.CASH,
            Payment.PaymentMethod.CARD,
            Payment.PaymentMethod.BANK_TRANSFER,
            Payment.PaymentMethod.INSTAPAY,
            Payment.PaymentMethod.EWALLET,
        )
        for index, method in enumerate(methods):
            with self.subTest(method=method):
                member = User.objects.create_user(
                    email=f"desk-{index}@nabd.test",
                    password=PASSWORD,
                    role=User.Role.MEMBER,
                )

                payment = desk.take_payment(
                    member,
                    "",
                    method,
                    plan=self.plan,
                )

                self.assertEqual(payment.status, Payment.Status.PAID)
                self.assertIsNotNone(payment.membership_id)

    def test_current_desk_membership_renewal_ignores_promo_code(self):
        today = timezone.localdate()
        membership = Membership.objects.create(
            member=self.member,
            plan=self.plan,
            start_date=today - timedelta(days=5),
            end_date=today + timedelta(days=20),
        )
        promo = PromoCode.objects.create(
            code="DESKRENEW",
            discount_type=PromoCode.DiscountType.PERCENTAGE,
            discount_value=Decimal("50"),
            expiry_date=today + timedelta(days=30),
            max_uses=2,
        )

        payment = desk.take_payment(
            self.member,
            membership.end_date.isoformat(),
            Payment.PaymentMethod.CASH,
            promo_code=promo.code,
        )

        promo.refresh_from_db()
        self.assertEqual(payment.membership, membership)
        self.assertIsNone(payment.promo_code)
        self.assertEqual(payment.discount_amount, Decimal("0.00"))
        self.assertEqual(promo.used_count, 0)

    def test_unpaid_payments_do_not_count_in_admin_or_desk_totals(self):
        paid_member = User.objects.create_user(
            email="paid@nabd.test",
            password=PASSWORD,
            role=User.Role.MEMBER,
        )
        pending_member = User.objects.create_user(
            email="pending@nabd.test",
            password=PASSWORD,
            role=User.Role.MEMBER,
        )
        failed_member = User.objects.create_user(
            email="failed@nabd.test",
            password=PASSWORD,
            role=User.Role.MEMBER,
        )
        paid = self.pending_payment(
            member=paid_member,
            status=Payment.Status.PAID,
        )
        self.pending_payment(
            member=pending_member,
            status=Payment.Status.PENDING,
        )
        self.pending_payment(
            member=failed_member,
            status=Payment.Status.FAILED,
        )

        totals = admin_context(timezone.localdate())["stats"]
        desk_data = desk.feed_context()

        self.assertEqual(totals["payments"], 1)
        self.assertEqual(totals["revenue"], paid.amount)
        self.assertEqual(desk_data["desk_stats"]["payments"], 1)
        self.assertEqual(
            [row["amount"] for row in desk_data["feed"] if row["amount"]],
            [paid.amount],
        )
        self.assertEqual(
            [row["member"].pk for row in desk_data["feed"]],
            [paid_member.pk],
        )

    def test_payment_paid_today_counts_in_current_month(self):
        now = timezone.now()
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        last_month = month_start - timedelta(days=1)
        payment_date = timezone.make_aware(
            datetime.combine(last_month.date(), datetime.min.time()),
            timezone.get_current_timezone(),
        )
        payment = self.pending_payment(payment_date=payment_date)

        paid = mark_paid(payment)
        totals = admin_context(timezone.localdate())["stats"]

        self.assertGreaterEqual(paid.payment_date, month_start)
        self.assertEqual(totals["payments"], 1)
        self.assertEqual(totals["revenue"], paid.amount)

    def test_pending_payment_invoice_returns_404(self):
        payment = self.pending_payment()
        self.client.force_login(self.member)

        response = self.client.get(
            reverse("invoice_detail", args=[payment.pk])
        )

        self.assertEqual(response.status_code, 404)

    @override_settings(
        INSTAPAY_NUMBER="",
        EWALLET_NUMBER="",
        PAYMOB_SECRET_KEY="",
        PAYMOB_PUBLIC_KEY="",
        PAYMOB_HMAC_SECRET="",
        PAYMOB_INTEGRATION_ID="",
    )
    def test_members_cannot_choose_unconfirmed_payment_methods(self):
        self.client.force_login(self.member)

        for method in (
            Payment.PaymentMethod.INSTAPAY,
            Payment.PaymentMethod.EWALLET,
            Payment.PaymentMethod.ONLINE,
        ):
            with self.subTest(method=method):
                response = self.client.post(
                    reverse("subscribe"),
                    {
                        "plan": self.plan.pk,
                        "payment_method": method,
                        "promo_code": "",
                    },
                )

                self.assertEqual(response.status_code, 200)
                self.assertFalse(
                    Payment.objects.filter(member=self.member).exists()
                )
                self.assertFalse(
                    Membership.objects.filter(member=self.member).exists()
                )
