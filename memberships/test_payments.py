from datetime import timedelta
from decimal import Decimal
from unittest import mock

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from memberships.models import Membership, MembershipPlan, Payment, PromoCode

PASSWORD = "Test-Pass-12345"


class PaymentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user(
            email="admin@nabd.test",
            password=PASSWORD,
            role=User.Role.ADMIN,
        )
        cls.trainer = User.objects.create_user(
            email="coach@nabd.test",
            password=PASSWORD,
            role=User.Role.TRAINER,
        )
        cls.member = User.objects.create_user(
            email="laila@nabd.test",
            password=PASSWORD,
            role=User.Role.MEMBER,
            first_name="Laila",
            last_name="Hassan",
        )
        cls.other = User.objects.create_user(
            email="omar@nabd.test",
            password=PASSWORD,
            role=User.Role.MEMBER,
        )
        cls.plan = MembershipPlan.objects.create(
            name="Quarterly",
            duration_days=90,
            price=Decimal("900.00"),
        )

    def new_member(self, email):
        return User.objects.create_user(
            email=email,
            password=PASSWORD,
            role=User.Role.MEMBER,
        )

    def give_membership(self, member=None, end_in=30, plan=None):
        today = timezone.localdate()
        return Membership.objects.create(
            member=member or self.member,
            plan=plan or self.plan,
            start_date=today - timedelta(days=10),
            end_date=today + timedelta(days=end_in),
        )

    def subscribe(self, member=None, **changes):
        self.client.force_login(member or self.member)
        data = {
            "plan": self.plan.pk,
            "payment_method": Payment.PaymentMethod.CARD,
            "promo_code": "",
        }
        data.update(changes)
        return self.client.post(reverse("subscribe"), data)

    def make_payment(self, membership, **changes):
        data = {
            "member": membership.member,
            "membership": membership,
            "plan": membership.plan,
            "amount": membership.plan.price,
            "discount_amount": Decimal("0.00"),
            "payment_method": Payment.PaymentMethod.CASH,
        }
        data.update(changes)
        payment = Payment(**data)
        payment.full_clean()
        payment.save()
        return payment

    def test_01_subscribing_records_the_full_plan_payment(self):
        before = timezone.now()

        response = self.subscribe(payment_method=Payment.PaymentMethod.CARD)

        self.assertRedirects(response, reverse("my_membership"))
        membership = Membership.objects.get(member=self.member)
        payment = Payment.objects.get(member=self.member)
        self.assertEqual(Membership.objects.filter(member=self.member).count(), 1)
        self.assertEqual(Payment.objects.filter(member=self.member).count(), 1)
        self.assertEqual(payment.membership, membership)
        self.assertEqual(payment.plan, self.plan)
        self.assertEqual(payment.amount, self.plan.price)
        self.assertEqual(payment.discount_amount, Decimal("0.00"))
        self.assertEqual(payment.payment_method, Payment.PaymentMethod.CARD)
        self.assertIsNotNone(payment.payment_date)
        self.assertGreaterEqual(payment.payment_date, before)

    def test_02_every_payment_method_is_accepted(self):
        methods = (
            Payment.PaymentMethod.CASH,
            Payment.PaymentMethod.CARD,
            Payment.PaymentMethod.BANK_TRANSFER,
        )
        for index, method in enumerate(methods):
            with self.subTest(method=method):
                member = self.new_member(f"method{index}@nabd.test")
                response = self.subscribe(member, payment_method=method)
                self.assertRedirects(response, reverse("my_membership"))
                payment = Payment.objects.get(member=member)
                self.assertEqual(payment.payment_method, method)
                self.assertEqual(Membership.objects.filter(member=member).count(), 1)

    def test_03_invalid_payment_method_creates_nothing(self):
        response = self.subscribe(payment_method="BITCOIN")

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Membership.objects.filter(member=self.member).exists())
        self.assertFalse(Payment.objects.filter(member=self.member).exists())

    def test_04_subscribe_rolls_back_membership_when_payment_save_fails(self):
        with mock.patch.object(Payment, "save", side_effect=RuntimeError("failed")):
            response = self.subscribe()

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Membership.objects.filter(member=self.member).exists())
        self.assertFalse(Payment.objects.filter(member=self.member).exists())

    def test_05_renew_rolls_back_end_date_when_payment_save_fails(self):
        membership = self.give_membership(end_in=20)
        original_end = membership.end_date
        self.client.force_login(self.member)

        with mock.patch.object(Payment, "save", side_effect=RuntimeError("failed")):
            response = self.client.post(
                reverse("renew_membership"),
                {"payment_method": Payment.PaymentMethod.CARD},
            )

        self.assertEqual(response.status_code, 200)
        membership.refresh_from_db()
        self.assertEqual(membership.end_date, original_end)
        self.assertFalse(Payment.objects.filter(member=self.member).exists())

    def test_06_renew_records_payment_and_extends_membership(self):
        membership = self.give_membership(end_in=20)
        original_end = membership.end_date
        self.client.force_login(self.member)

        response = self.client.post(
            reverse("renew_membership"),
            {"payment_method": Payment.PaymentMethod.BANK_TRANSFER},
        )

        self.assertRedirects(response, reverse("my_membership"))
        membership.refresh_from_db()
        self.assertEqual(membership.end_date, original_end + timedelta(days=self.plan.duration_days))
        self.assertEqual(Payment.objects.filter(member=self.member).count(), 1)
        payment = Payment.objects.get(member=self.member)
        self.assertEqual(payment.membership, membership)
        self.assertEqual(payment.plan, self.plan)
        self.assertEqual(payment.amount, self.plan.price)
        self.assertEqual(payment.payment_method, Payment.PaymentMethod.BANK_TRANSFER)

    def test_07_subscribe_refuses_a_nonexpired_membership(self):
        membership = self.give_membership(end_in=20)

        response = self.subscribe()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Membership.objects.filter(member=self.member).count(), 1)
        self.assertEqual(Membership.objects.get(member=self.member), membership)
        self.assertFalse(Payment.objects.filter(member=self.member).exists())

    def test_08_payment_rejects_amount_not_matching_discounted_price(self):
        membership = self.give_membership()
        payment = Payment(
            member=self.member,
            membership=membership,
            plan=self.plan,
            amount=Decimal("899.99"),
            discount_amount=Decimal("0.00"),
            payment_method=Payment.PaymentMethod.CASH,
        )

        with self.assertRaises(ValidationError):
            payment.full_clean()

    def test_09_payment_rejects_discount_without_promo_code(self):
        membership = self.give_membership()
        payment = Payment(
            member=self.member,
            membership=membership,
            plan=self.plan,
            amount=Decimal("850.00"),
            discount_amount=Decimal("50.00"),
            payment_method=Payment.PaymentMethod.CASH,
        )

        with self.assertRaises(ValidationError):
            payment.full_clean()

    def test_10_payment_rejects_promo_code_with_zero_discount(self):
        membership = self.give_membership()
        promo = PromoCode.objects.create(
            code="ZERO",
            discount_type=PromoCode.DiscountType.FIXED,
            discount_value=Decimal("10.00"),
            expiry_date=timezone.localdate() + timedelta(days=1),
            max_uses=2,
        )
        payment = Payment(
            member=self.member,
            membership=membership,
            plan=self.plan,
            amount=self.plan.price,
            discount_amount=Decimal("0.00"),
            promo_code=promo,
            payment_method=Payment.PaymentMethod.CASH,
        )

        with self.assertRaises(ValidationError):
            payment.full_clean()

    def test_11_payment_rejects_membership_of_another_member(self):
        membership = self.give_membership(member=self.other)
        payment = Payment(
            member=self.member,
            membership=membership,
            plan=self.plan,
            amount=self.plan.price,
            payment_method=Payment.PaymentMethod.CASH,
        )

        with self.assertRaises(ValidationError):
            payment.full_clean()

    def test_12_payment_rejects_a_plan_different_from_membership_plan(self):
        membership = self.give_membership()
        other_plan = MembershipPlan.objects.create(
            name="Monthly",
            duration_days=30,
            price=Decimal("400.00"),
        )
        payment = Payment(
            member=self.member,
            membership=membership,
            plan=other_plan,
            amount=other_plan.price,
            payment_method=Payment.PaymentMethod.CASH,
        )

        with self.assertRaises(ValidationError):
            payment.full_clean()

    def test_13_invoice_numbers_are_unique_and_not_empty(self):
        first_membership = self.give_membership()
        first = self.make_payment(first_membership)
        second_member = self.new_member("second@nabd.test")
        second_membership = self.give_membership(member=second_member)
        second = self.make_payment(second_membership)

        self.assertTrue(first.invoice_number)
        self.assertTrue(second.invoice_number)
        self.assertNotEqual(first.invoice_number, second.invoice_number)

    def test_14_subtotal_adds_amount_and_discount(self):
        membership = self.give_membership()
        promo = PromoCode.objects.create(
            code="SUBTOTAL",
            discount_type=PromoCode.DiscountType.FIXED,
            discount_value=Decimal("50.00"),
            expiry_date=timezone.localdate() + timedelta(days=1),
            max_uses=2,
        )
        payment = self.make_payment(
            membership,
            amount=Decimal("850.00"),
            discount_amount=Decimal("50.00"),
            promo_code=promo,
        )

        self.assertEqual(payment.subtotal, Decimal("900.00"))

    def test_15_payment_history_contains_only_logged_in_members_payments(self):
        own_membership = self.give_membership()
        self.make_payment(own_membership)
        other_membership = self.give_membership(member=self.other)
        self.make_payment(other_membership)
        self.client.force_login(self.member)

        response = self.client.get(reverse("payment_history"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context["payments"].values_list("member_id", flat=True)), [self.member.pk])
        self.assertContains(response, self.member.email)
        self.assertNotContains(response, self.other.email)

    def test_16_member_without_payments_gets_payment_history_page(self):
        self.client.force_login(self.member)

        response = self.client.get(reverse("payment_history"))

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["payments"].exists())

    def test_17_invoice_owner_sees_invoice_number(self):
        payment = self.make_payment(self.give_membership())
        self.client.force_login(self.member)

        response = self.client.get(reverse("invoice_detail", args=[payment.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, payment.invoice_number)

    def test_18_another_member_cannot_open_an_invoice(self):
        payment = self.make_payment(self.give_membership())
        self.client.force_login(self.other)

        response = self.client.get(reverse("invoice_detail", args=[payment.pk]))

        self.assertEqual(response.status_code, 404)

    def test_19_staff_cannot_open_an_invoice(self):
        payment = self.make_payment(self.give_membership())
        url = reverse("invoice_detail", args=[payment.pk])

        for user in (self.admin, self.trainer):
            with self.subTest(role=user.role):
                self.client.force_login(user)
                self.assertEqual(self.client.get(url).status_code, 403)

    def test_20_payment_pages_reject_staff_and_redirect_guests(self):
        payment = self.make_payment(self.give_membership())
        urls = [
            reverse("payment_history"),
            reverse("invoice_detail", args=[payment.pk]),
        ]

        for user in (self.admin, self.trainer):
            with self.subTest(role=user.role):
                self.client.force_login(user)
                for url in urls:
                    self.assertEqual(self.client.get(url).status_code, 403)

        self.client.logout()
        for url in urls:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302)
            self.assertIn(reverse("login"), response["Location"])
