"""Membership plans (#7): what admins can do with plans and what members see."""
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from memberships.forms import SubscribeForm
from memberships.models import Membership, MembershipPlan


PASSWORD = "Test-Pass-12345"


class PlanTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user(
            email="plans-admin@nabd.test",
            password=PASSWORD,
            role=User.Role.ADMIN,
        )
        cls.member = User.objects.create_user(
            email="plans-member@nabd.test",
            password=PASSWORD,
            role=User.Role.MEMBER,
        )
        cls.monthly = MembershipPlan.objects.create(
            name="Monthly",
            duration_days=30,
            price=Decimal("600.00"),
        )
        cls.annual = MembershipPlan.objects.create(
            name="Annual",
            duration_days=365,
            price=Decimal("5400.00"),
        )
        cls.retired = MembershipPlan.objects.create(
            name="Summer 2025",
            duration_days=60,
            price=Decimal("900.00"),
            is_active=False,
        )

    def plan_data(self, **changes):
        data = {
            "name": "3 Months",
            "duration_days": "90",
            "price": "1500.00",
            "is_active": "on",
        }
        data.update(changes)
        return data

    def test_admin_creates_a_plan(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse("plan_create"), self.plan_data())
        self.assertRedirects(response, reverse("plan_list"))
        plan = MembershipPlan.objects.get(name="3 Months")
        self.assertEqual(plan.duration_days, 90)
        self.assertEqual(plan.price, Decimal("1500.00"))
        self.assertTrue(plan.is_active)

    def test_plan_created_without_the_active_box_is_inactive(self):
        self.client.force_login(self.admin)
        data = self.plan_data()
        del data["is_active"]
        self.client.post(reverse("plan_create"), data)
        self.assertFalse(MembershipPlan.objects.get(name="3 Months").is_active)

    def test_price_must_be_above_zero(self):
        self.client.force_login(self.admin)
        for price in ("0", "0.00", "-10"):
            response = self.client.post(
                reverse("plan_create"), self.plan_data(price=price)
            )
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context["form"].errors["price"])
        self.assertFalse(MembershipPlan.objects.filter(name="3 Months").exists())

    def test_duration_must_be_at_least_one_day(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("plan_create"), self.plan_data(duration_days="0")
        )
        self.assertTrue(response.context["form"].errors["duration_days"])
        self.assertFalse(MembershipPlan.objects.filter(name="3 Months").exists())

    def test_plan_names_are_unique(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("plan_create"), self.plan_data(name="Monthly")
        )
        self.assertTrue(response.context["form"].errors["name"])
        self.assertEqual(MembershipPlan.objects.filter(name="Monthly").count(), 1)

    def test_admin_edits_a_plan(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("plan_edit", args=[self.monthly.pk]))
        self.assertEqual(response.context["form"].instance, self.monthly)
        self.assertFalse(response.context["is_new"])

        response = self.client.post(
            reverse("plan_edit", args=[self.monthly.pk]),
            self.plan_data(name="Monthly", duration_days="31", price="650"),
        )
        self.assertRedirects(response, reverse("plan_list"))
        self.monthly.refresh_from_db()
        self.assertEqual(self.monthly.duration_days, 31)
        self.assertEqual(self.monthly.price, Decimal("650.00"))

    def test_editing_a_missing_plan_is_404(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("plan_edit", args=[99999]))
        self.assertEqual(response.status_code, 404)

    def test_changing_a_price_does_not_change_existing_memberships(self):
        today = timezone.localdate()
        membership = Membership.objects.create(
            member=self.member,
            plan=self.monthly,
            start_date=today,
            end_date=today + timedelta(days=30),
        )
        self.client.force_login(self.admin)
        self.client.post(
            reverse("plan_edit", args=[self.monthly.pk]),
            self.plan_data(name="Monthly", duration_days="45", price="700"),
        )
        membership.refresh_from_db()
        self.assertEqual(membership.end_date, today + timedelta(days=30))

    def test_admin_deletes_an_unused_plan(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse("plan_delete", args=[self.annual.pk]))
        self.assertRedirects(response, reverse("plan_list"))
        self.assertFalse(MembershipPlan.objects.filter(pk=self.annual.pk).exists())

    def test_plan_in_use_is_kept_with_a_message(self):
        today = timezone.localdate()
        Membership.objects.create(
            member=self.member,
            plan=self.monthly,
            start_date=today,
            end_date=today + timedelta(days=30),
        )
        self.client.force_login(self.admin)
        response = self.client.post(reverse("plan_delete", args=[self.monthly.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "has members and cannot be deleted")
        self.assertTrue(MembershipPlan.objects.filter(pk=self.monthly.pk).exists())

    def test_delete_needs_post(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("plan_delete", args=[self.annual.pk]))
        self.assertEqual(response.status_code, 405)
        self.assertTrue(MembershipPlan.objects.filter(pk=self.annual.pk).exists())

    def test_admin_sees_every_plan_and_members_only_active_ones(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("plan_list"))
        self.assertEqual(
            set(response.context["plans"]),
            {self.monthly, self.annual, self.retired},
        )
        self.assertContains(response, "Inactive")
        self.assertContains(response, reverse("plan_create"))

        self.client.force_login(self.member)
        response = self.client.get(reverse("plan_list"))
        self.assertEqual(set(response.context["plans"]), {self.monthly, self.annual})
        self.assertNotContains(response, "Summer 2025")
        self.assertNotContains(response, reverse("plan_create"))

    def test_plans_are_listed_cheapest_first(self):
        self.client.force_login(self.member)
        response = self.client.get(reverse("plan_list"))
        self.assertEqual(list(response.context["plans"]), [self.monthly, self.annual])

    def test_subscribe_form_offers_only_active_plans(self):
        form = SubscribeForm()
        self.assertEqual(
            set(form.fields["plan"].queryset),
            {self.monthly, self.annual},
        )

    def test_member_cannot_subscribe_to_an_inactive_plan(self):
        form = SubscribeForm(
            data={"plan": self.retired.pk, "payment_method": "CASH"}
        )
        self.assertFalse(form.is_valid())
        self.assertIn("plan", form.errors)

        with self.assertRaises(ValidationError):
            Membership.subscribe(self.member, self.retired)
        self.assertFalse(Membership.objects.filter(member=self.member).exists())

    def test_member_on_a_retired_plan_can_still_renew_it(self):
        today = timezone.localdate()
        membership = Membership.objects.create(
            member=self.member,
            plan=self.retired,
            start_date=today,
            end_date=today + timedelta(days=60),
        )
        membership.renew()
        membership.refresh_from_db()
        self.assertEqual(membership.end_date, today + timedelta(days=120))