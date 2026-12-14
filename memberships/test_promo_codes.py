from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from memberships.models import Membership, MembershipPlan, Payment, PromoCode

PASSWORD = "Test-Pass-12345"


class PromoCodeTests(TestCase):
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
        )
        cls.other_member = User.objects.create_user(
            email="omar@nabd.test",
            password=PASSWORD,
            role=User.Role.MEMBER,
        )
        cls.plan = MembershipPlan.objects.create(
            name="Quarterly",
            duration_days=90,
            price=Decimal("900.00"),
        )

    def make_promo(
        self,
        code="SAVE10",
        discount_type=PromoCode.DiscountType.PERCENTAGE,
        discount_value=Decimal("10.00"),
        expiry_date=None,
        max_uses=10,
        used_count=0,
        is_active=True,
    ):
        return PromoCode.objects.create(
            code=code,
            discount_type=discount_type,
            discount_value=discount_value,
            expiry_date=expiry_date or timezone.localdate() + timedelta(days=10),
            max_uses=max_uses,
            used_count=used_count,
            is_active=is_active,
        )

    def promo_form_data(self, **changes):
        today = timezone.localdate()
        data = {
            "code": "SAVE10",
            "discount_type": PromoCode.DiscountType.PERCENTAGE,
            "discount_value": "10.00",
            "expiry_date": (today + timedelta(days=10)).isoformat(),
            "max_uses": "10",
            "is_active": "on",
        }
        data.update(changes)
        return data

    def subscribe(self, member=None, code=""):
        self.client.force_login(member or self.member)
        return self.client.post(
            reverse("subscribe"),
            {
                "plan": self.plan.pk,
                "payment_method": Payment.PaymentMethod.CARD,
                "promo_code": code,
            },
        )

    def test_01_percentage_discount_is_ten_percent_of_price(self):
        promo = self.make_promo()

        self.assertEqual(promo.calculate_discount(Decimal("900.00")), Decimal("90.00"))

    def test_02_fixed_discount_is_subtracted_from_price(self):
        promo = self.make_promo(
            discount_type=PromoCode.DiscountType.FIXED,
            discount_value=Decimal("50.00"),
        )

        self.assertEqual(promo.calculate_discount(Decimal("900.00")), Decimal("50.00"))

    def test_03_full_percentage_discount_is_capped_at_price_in_model(self):
        promo = self.make_promo(discount_value=Decimal("100.00"))

        self.assertEqual(promo.calculate_discount(Decimal("900.00")), Decimal("900.00"))

    def test_04_full_percentage_discount_makes_zero_payment(self):
        self.make_promo(code="FREE", discount_value=Decimal("100.00"))

        response = self.subscribe(code="FREE")

        self.assertRedirects(response, reverse("my_membership"))
        self.assertEqual(Payment.objects.get(member=self.member).amount, Decimal("0.00"))
        self.assertEqual(Payment.objects.get(member=self.member).discount_amount, self.plan.price)

    def test_05_fixed_discount_above_price_is_capped_in_model(self):
        promo = self.make_promo(
            discount_type=PromoCode.DiscountType.FIXED,
            discount_value=Decimal("1200.00"),
        )

        self.assertEqual(promo.calculate_discount(Decimal("900.00")), Decimal("900.00"))

    def test_06_fixed_discount_above_price_makes_zero_payment(self):
        self.make_promo(
            code="TOOMUCH",
            discount_type=PromoCode.DiscountType.FIXED,
            discount_value=Decimal("1200.00"),
        )

        response = self.subscribe(code="TOOMUCH")

        self.assertRedirects(response, reverse("my_membership"))
        self.assertEqual(Payment.objects.get(member=self.member).amount, Decimal("0.00"))

    def test_07_discount_rounds_half_up_to_two_decimal_places(self):
        promo = self.make_promo(discount_value=Decimal("10.00"))

        self.assertEqual(promo.calculate_discount(Decimal("33.35")), Decimal("3.34"))

    def test_08_expired_code_is_rejected_by_model(self):
        promo = self.make_promo(expiry_date=timezone.localdate() - timedelta(days=1))

        with self.assertRaises(ValidationError):
            promo.calculate_discount(self.plan.price)

    def test_09_expired_code_is_rejected_by_subscribe_without_side_effects(self):
        today = timezone.localdate()
        promo = self.make_promo(
            expiry_date=today - timedelta(days=1),
            used_count=2,
        )

        response = self.subscribe(code=promo.code)

        self.assertEqual(response.status_code, 200)
        self.assertIn("promo_code", response.context["form"].errors)
        self.assertFalse(Membership.objects.filter(member=self.member).exists())
        self.assertFalse(Payment.objects.filter(member=self.member).exists())
        promo.refresh_from_db()
        self.assertEqual(promo.used_count, 2)

    def test_10_code_expiring_today_can_be_used(self):
        promo = self.make_promo(code="TODAY", expiry_date=timezone.localdate())

        response = self.subscribe(code=promo.code)

        self.assertRedirects(response, reverse("my_membership"))
        promo.refresh_from_db()
        self.assertEqual(promo.used_count, 1)
        self.assertEqual(Payment.objects.get(member=self.member).promo_code, promo)

    def test_11_fully_used_code_is_rejected_without_incrementing_use_count(self):
        promo = self.make_promo(max_uses=2, used_count=2)

        response = self.subscribe(code=promo.code)

        self.assertEqual(response.status_code, 200)
        self.assertIn("promo_code", response.context["form"].errors)
        self.assertFalse(Membership.objects.filter(member=self.member).exists())
        self.assertFalse(Payment.objects.filter(member=self.member).exists())
        promo.refresh_from_db()
        self.assertEqual(promo.used_count, 2)

    def test_12_inactive_code_is_rejected(self):
        promo = self.make_promo(is_active=False)

        response = self.subscribe(code=promo.code)

        self.assertEqual(response.status_code, 200)
        self.assertIn("promo_code", response.context["form"].errors)
        self.assertFalse(Membership.objects.filter(member=self.member).exists())
        self.assertFalse(Payment.objects.filter(member=self.member).exists())

    def test_13_unknown_code_is_rejected_without_creating_records(self):
        response = self.subscribe(code="NOTREAL")

        self.assertEqual(response.status_code, 200)
        self.assertIn("promo_code", response.context["form"].errors)
        self.assertFalse(Membership.objects.filter(member=self.member).exists())
        self.assertFalse(Payment.objects.filter(member=self.member).exists())

    def test_14_successful_use_increments_once_and_links_payment(self):
        promo = self.make_promo()

        response = self.subscribe(code=promo.code)

        self.assertRedirects(response, reverse("my_membership"))
        promo.refresh_from_db()
        payment = Payment.objects.get(member=self.member)
        self.assertEqual(promo.used_count, 1)
        self.assertEqual(payment.promo_code, promo)

    def test_15_single_use_code_is_rejected_for_a_second_member(self):
        promo = self.make_promo(code="ONCE", max_uses=1)
        first_response = self.subscribe(self.member, code=promo.code)

        self.assertRedirects(first_response, reverse("my_membership"))
        second_response = self.subscribe(self.other_member, code=promo.code)

        self.assertEqual(second_response.status_code, 200)
        self.assertIn("promo_code", second_response.context["form"].errors)
        promo.refresh_from_db()
        self.assertEqual(promo.used_count, 1)
        self.assertEqual(Payment.objects.filter(promo_code=promo).count(), 1)
        self.assertFalse(Membership.objects.filter(member=self.other_member).exists())

    def test_16_code_is_saved_trimmed_and_uppercase(self):
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("promo_code_create"),
            self.promo_form_data(code="  summer10  "),
        )

        self.assertRedirects(response, reverse("promo_code_list"))
        self.assertTrue(PromoCode.objects.filter(code="SUMMER10").exists())

    def test_17_lowercase_spaced_code_matches_saved_code(self):
        promo = self.make_promo(code="SUMMER10")

        response = self.subscribe(code=" summer10 ")

        self.assertRedirects(response, reverse("my_membership"))
        payment = Payment.objects.get(member=self.member)
        self.assertEqual(payment.promo_code, promo)

    def test_18_admin_can_create_a_promo_code(self):
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("promo_code_create"),
            self.promo_form_data(code="NEWCODE"),
        )

        self.assertRedirects(response, reverse("promo_code_list"))
        promo = PromoCode.objects.get(code="NEWCODE")
        self.assertEqual(promo.discount_value, Decimal("10.00"))

    def test_19_admin_can_edit_a_promo_code(self):
        promo = self.make_promo(code="EDITME")
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("promo_code_edit", args=[promo.pk]),
            self.promo_form_data(code="EDITME", discount_value="25.00"),
        )

        self.assertRedirects(response, reverse("promo_code_list"))
        promo.refresh_from_db()
        self.assertEqual(promo.discount_value, Decimal("25.00"))

    def test_20_admin_can_deactivate_a_code_and_it_is_rejected(self):
        promo = self.make_promo(code="OFF")
        self.client.force_login(self.admin)
        data = self.promo_form_data(code="OFF")
        data.pop("is_active")

        response = self.client.post(
            reverse("promo_code_edit", args=[promo.pk]),
            data,
        )

        self.assertEqual(response.status_code, 302)
        promo.refresh_from_db()
        self.assertFalse(promo.is_active)
        response = self.subscribe(code="OFF")
        self.assertEqual(response.status_code, 200)
        self.assertIn("promo_code", response.context["form"].errors)
        self.assertFalse(Membership.objects.filter(member=self.member).exists())
        self.assertFalse(Payment.objects.filter(member=self.member).exists())

    def test_21_percentage_above_one_hundred_is_rejected_by_form(self):
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("promo_code_create"),
            self.promo_form_data(discount_value="100.01"),
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("discount_value", response.context["form"].errors)
        self.assertFalse(PromoCode.objects.filter(code="SAVE10").exists())

    def test_22_zero_discount_value_is_rejected_by_form(self):
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("promo_code_create"),
            self.promo_form_data(discount_value="0"),
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("discount_value", response.context["form"].errors)
        self.assertFalse(PromoCode.objects.filter(code="SAVE10").exists())

    def test_23_negative_discount_value_is_rejected_by_form(self):
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("promo_code_create"),
            self.promo_form_data(discount_value="-1"),
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("discount_value", response.context["form"].errors)
        self.assertFalse(PromoCode.objects.filter(code="SAVE10").exists())

    def test_24_zero_maximum_uses_is_rejected_by_form(self):
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("promo_code_create"),
            self.promo_form_data(max_uses="0"),
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("max_uses", response.context["form"].errors)
        self.assertFalse(PromoCode.objects.filter(code="SAVE10").exists())

    def test_25_edit_rejects_maximum_uses_below_used_count(self):
        promo = self.make_promo(code="USED", max_uses=5, used_count=3)
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("promo_code_edit", args=[promo.pk]),
            self.promo_form_data(code="USED", max_uses="2"),
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("max_uses", response.context["form"].errors)
        promo.refresh_from_db()
        self.assertEqual(promo.max_uses, 5)

    def test_26_case_insensitive_duplicate_code_is_rejected(self):
        self.make_promo(code="SUMMER10")
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("promo_code_create"),
            self.promo_form_data(code="summer10"),
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("code", response.context["form"].errors)
        self.assertEqual(PromoCode.objects.filter(code="SUMMER10").count(), 1)

    def test_27_admin_can_open_promo_code_list(self):
        self.client.force_login(self.admin)

        response = self.client.get(reverse("promo_code_list"))

        self.assertEqual(response.status_code, 200)

    def test_28_members_and_trainers_cannot_open_promo_pages(self):
        urls = [
            reverse("promo_code_list"),
            reverse("promo_code_create"),
            reverse("promo_code_edit", args=[self.make_promo().pk]),
        ]

        for user in (self.member, self.trainer):
            with self.subTest(role=user.role):
                self.client.force_login(user)
                for url in urls:
                    self.assertEqual(self.client.get(url).status_code, 403)

    def test_29_guests_are_redirected_from_promo_pages_to_login(self):
        urls = [
            reverse("promo_code_list"),
            reverse("promo_code_create"),
            reverse("promo_code_edit", args=[self.make_promo().pk]),
        ]
        self.client.logout()

        for url in urls:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302)
            self.assertIn(reverse("login"), response["Location"])
