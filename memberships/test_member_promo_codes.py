"""Promo codes for one member and promo codes on the renew page (#46)."""
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from memberships.forms import PromoCodeForm, SubscribeForm
from memberships.models import Membership, MembershipPlan, Payment, PromoCode


PASSWORD = "Test-Pass-12345"


class MemberPromoCodeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user(
            email="promo-admin@nabd.test", password=PASSWORD, role=User.Role.ADMIN,
        )
        cls.owner = User.objects.create_user(
            email="owner@nabd.test", password=PASSWORD, role=User.Role.MEMBER,
            first_name="Omar", last_name="Khaled",
        )
        cls.other = User.objects.create_user(
            email="other@nabd.test", password=PASSWORD, role=User.Role.MEMBER,
            first_name="Mona", last_name="Saleh",
        )
        cls.trainer = User.objects.create_user(
            email="coach@nabd.test", password=PASSWORD, role=User.Role.TRAINER,
        )
        cls.plan = MembershipPlan.objects.create(
            name="3 Months", duration_days=90, price=Decimal("1500.00"),
        )

    def setUp(self):
        self.today = timezone.localdate()
        self.code = PromoCode.objects.create(
            code="COACH-OMAR",
            discount_type=PromoCode.DiscountType.PERCENTAGE,
            discount_value=Decimal("10"),
            expiry_date=self.today + timedelta(days=30),
            max_uses=1,
            member=self.owner,
        )

    def give(self, member, start=-5, end=25):
        return Membership.objects.create(
            member=member,
            plan=self.plan,
            start_date=self.today + timedelta(days=start),
            end_date=self.today + timedelta(days=end),
        )

    # The model rule

    def test_code_made_for_one_member_is_refused_for_another(self):
        with self.assertRaisesMessage(ValidationError, "for another member"):
            self.code.calculate_discount(self.plan.price, self.other)

    def test_member_only_code_is_refused_without_a_member(self):
        with self.assertRaises(ValidationError):
            self.code.calculate_discount(self.plan.price)

    def test_owner_gets_the_discount(self):
        self.assertEqual(
            self.code.calculate_discount(self.plan.price, self.owner),
            Decimal("150.00"),
        )

    def test_code_without_a_member_works_for_everyone(self):
        shared = PromoCode.objects.create(
            code="EVERYONE",
            discount_type=PromoCode.DiscountType.FIXED,
            discount_value=Decimal("100"),
            expiry_date=self.today + timedelta(days=30),
            max_uses=10,
        )
        self.assertTrue(shared.is_for(self.other))
        self.assertTrue(shared.is_for(None))
        self.assertEqual(shared.calculate_discount(self.plan.price, self.other), Decimal("100.00"))

    def test_code_can_only_be_limited_to_a_member(self):
        self.code.member = self.trainer
        with self.assertRaises(ValidationError) as caught:
            self.code.full_clean()
        self.assertIn("member", caught.exception.message_dict)

    # Admin pages

    def test_admin_limits_a_code_to_one_member(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse("promo_code_create"), {
            "code": "only-mona",
            "discount_type": "FIXED",
            "discount_value": "200",
            "expiry_date": (self.today + timedelta(days=20)).isoformat(),
            "max_uses": "1",
            "member": self.other.pk,
            "is_active": "on",
        })
        self.assertRedirects(response, reverse("promo_code_list"))
        promo = PromoCode.objects.get(code="ONLY-MONA")
        self.assertEqual(promo.member, self.other)
        self.assertEqual(promo.source, PromoCode.Source.ADMIN)

    def test_admin_form_offers_only_active_members(self):
        User.objects.create_user(
            email="gone@nabd.test", password=PASSWORD, role=User.Role.MEMBER, is_active=False,
        )
        choices = set(PromoCodeForm().fields["member"].queryset)
        self.assertEqual(choices, {self.owner, self.other})
        self.assertFalse(PromoCodeForm().fields["member"].required)

    def test_promo_list_shows_and_filters_who_can_use_a_code(self):
        PromoCode.objects.create(
            code="EVERYONE", discount_type="FIXED", discount_value=Decimal("50"),
            expiry_date=self.today + timedelta(days=30), max_uses=5,
        )
        self.client.force_login(self.admin)
        response = self.client.get(reverse("promo_code_list"))
        self.assertContains(response, "Omar Khaled")
        self.assertContains(response, "Every member")
        self.assertEqual(response.context["count_member"], 1)
        self.assertEqual(response.context["count_everyone"], 1)

        response = self.client.get(reverse("promo_code_list") + "?who=member")
        self.assertEqual([p.code for p in response.context["promo_codes"]], ["COACH-OMAR"])
        response = self.client.get(reverse("promo_code_list") + "?who=everyone")
        self.assertEqual([p.code for p in response.context["promo_codes"]], ["EVERYONE"])

    # Subscribe page

    def test_subscribe_refuses_another_members_code(self):
        form = SubscribeForm(
            data={"plan": self.plan.pk, "payment_method": "CASH", "promo_code": "coach-omar"},
            member=self.other,
        )
        self.assertFalse(form.is_valid())
        self.assertIn("for another member", str(form.errors["promo_code"]))

        self.client.force_login(self.other)
        response = self.client.post(reverse("subscribe"), {
            "plan": self.plan.pk, "payment_method": "CASH", "promo_code": "COACH-OMAR",
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Payment.objects.exists())
        self.code.refresh_from_db()
        self.assertEqual(self.code.used_count, 0)

    def test_owner_subscribes_with_their_code(self):
        self.client.force_login(self.owner)
        self.client.post(reverse("subscribe"), {
            "plan": self.plan.pk, "payment_method": "CASH", "promo_code": "COACH-OMAR",
        })
        payment = Payment.objects.get(member=self.owner)
        self.assertEqual(payment.promo_code, self.code)
        self.assertEqual(payment.amount, Decimal("1350.00"))

    def test_subscribe_link_fills_in_the_code(self):
        self.client.force_login(self.owner)
        response = self.client.get(reverse("subscribe") + "?code=coach-omar")
        self.assertEqual(response.context["form"].initial["promo_code"], "COACH-OMAR")

    def test_a_payment_service_call_cannot_use_another_members_code(self):
        from memberships import payments
        with self.assertRaises(payments.PromoCodeError):
            payments.create_payment(self.other, self.plan, "CASH", promo_code="COACH-OMAR")

    # Renew page

    def test_renew_page_applies_the_code_and_saves_it_with_the_payment(self):
        membership = self.give(self.owner)
        self.client.force_login(self.owner)
        response = self.client.post(reverse("renew_membership"), {
            "payment_method": "CASH", "promo_code": " coach-omar ",
        })
        self.assertRedirects(response, reverse("my_membership"))
        payment = Payment.objects.get(member=self.owner)
        self.assertEqual(payment.promo_code, self.code)
        self.assertEqual(payment.discount_amount, Decimal("150.00"))
        self.assertEqual(payment.amount, Decimal("1350.00"))
        self.assertEqual(payment.membership, membership)
        membership.refresh_from_db()
        self.assertEqual(membership.end_date, self.today + timedelta(days=115))
        self.code.refresh_from_db()
        self.assertEqual(self.code.used_count, 1)

    def test_renew_page_refuses_a_code_made_for_another_member(self):
        membership = self.give(self.other)
        self.client.force_login(self.other)
        response = self.client.post(reverse("renew_membership"), {
            "payment_method": "CASH", "promo_code": "COACH-OMAR",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "This code is for another member.")
        self.assertFalse(Payment.objects.exists())
        membership.refresh_from_db()
        self.assertEqual(membership.end_date, self.today + timedelta(days=25))

    def test_renew_page_without_a_code_charges_the_full_price(self):
        self.give(self.other)
        self.client.force_login(self.other)
        self.client.post(reverse("renew_membership"), {"payment_method": "CASH", "promo_code": ""})
        payment = Payment.objects.get(member=self.other)
        self.assertIsNone(payment.promo_code)
        self.assertEqual(payment.amount, self.plan.price)

    def test_renew_page_refuses_a_used_up_code(self):
        self.give(self.owner)
        self.code.used_count = 1
        self.code.save()
        self.client.force_login(self.owner)
        response = self.client.post(reverse("renew_membership"), {
            "payment_method": "CASH", "promo_code": "COACH-OMAR",
        })
        self.assertContains(response, "usage limit")
        self.assertFalse(Payment.objects.exists())

    def test_my_membership_shows_the_discount_before_paying(self):
        self.give(self.owner)
        self.client.force_login(self.owner)
        response = self.client.get(reverse("my_membership") + "?promo_code=coach-omar")
        preview = response.context["promo_preview"]
        self.assertEqual(preview["discount"], Decimal("150.00"))
        self.assertEqual(preview["total"], Decimal("1350.00"))
        self.assertTrue(preview["only_you"])
        self.assertContains(response, 'name="promo_code" value="COACH-OMAR"')

    def test_my_membership_preview_shows_the_refusal(self):
        self.give(self.other)
        self.client.force_login(self.other)
        response = self.client.get(reverse("my_membership") + "?promo_code=COACH-OMAR")
        self.assertIsNone(response.context["promo_preview"])
        self.assertEqual(response.context["promo_error"], "This code is for another member.")

    def test_desk_cannot_use_a_members_code_for_someone_else(self):
        receptionist = User.objects.create_user(
            email="desk@nabd.test", password=PASSWORD, role=User.Role.RECEPTIONIST,
        )
        self.client.force_login(receptionist)
        response = self.client.post(reverse("record_payment"), {
            "member": self.other.email,
            "end_date": "",
            "plan": self.plan.pk,
            "payment_method": "CASH",
            "promo_code": "COACH-OMAR",
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Payment.objects.exists())