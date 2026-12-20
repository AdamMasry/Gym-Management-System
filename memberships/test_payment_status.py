from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from accounts.models import User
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
