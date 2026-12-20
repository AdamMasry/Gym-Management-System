from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User

from .models import CheckIn, Membership, MembershipPlan, Payment, PromoCode

PASSWORD = "Test-Pass-12345"


class FrontDeskTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = cls.make_user("admin@nabd.test", User.Role.ADMIN)
        cls.trainer = cls.make_user("coach@nabd.test", User.Role.TRAINER)
        cls.receptionist = cls.make_user("desk@nabd.test", User.Role.RECEPTIONIST)
        cls.member = cls.make_user("laila@nabd.test", User.Role.MEMBER, first_name="Laila", last_name="Hassan")
        cls.monthly = MembershipPlan.objects.create(name="Monthly", duration_days=30, price="600.00")
        cls.quarterly = MembershipPlan.objects.create(name="Quarterly", duration_days=90, price="1500.00")
        cls.today = timezone.localdate()

    @staticmethod
    def make_user(email, role, **extra):
        return User.objects.create_user(email=email, password=PASSWORD, role=role, **extra)

    def setUp(self):
        self.client.force_login(self.receptionist)

    def give_membership(self, end_in, member=None, **extra):
        return Membership.objects.create(
            member=member or self.member,
            plan=self.monthly,
            start_date=self.today - timedelta(days=40),
            end_date=self.today + timedelta(days=end_in),
            **extra,
        )

    def pay(self, end_date="", **changes):
        data = {
            "member": self.member.pk,
            "end_date": end_date,
            "plan": self.quarterly.pk,
            "payment_method": "CASH",
            "promo_code": "",
            **changes,
        }
        return self.client.post(reverse("record_payment"), data)

    # What a receptionist cannot do

    def test_receptionist_gets_403_on_plan_editing(self):
        edit = reverse("plan_edit", args=[self.monthly.pk])
        data = {"name": "Monthly", "duration_days": 30, "price": "1.00", "is_active": "on"}
        self.assertEqual(self.client.get(edit).status_code, 403)
        self.assertEqual(self.client.post(edit, data).status_code, 403)
        self.assertEqual(self.client.post(reverse("plan_create"), data).status_code, 403)
        self.assertEqual(self.client.post(reverse("plan_delete", args=[self.monthly.pk])).status_code, 403)
        self.monthly.refresh_from_db()
        self.assertEqual(self.monthly.price, Decimal("600.00"))
        self.assertEqual(MembershipPlan.objects.count(), 2)

    def test_receptionist_gets_403_on_users_and_promo_codes(self):
        urls = [
            reverse("admin_panel"),
            reverse("user_list"),
            reverse("user_create"),
            reverse("user_edit", args=[self.receptionist.pk]),
            reverse("promo_code_list"),
            reverse("promo_code_create"),
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 403)
                self.assertEqual(self.client.post(url, {"role": "ADMIN"}).status_code, 403)
        self.receptionist.refresh_from_db()
        self.assertEqual(self.receptionist.role, User.Role.RECEPTIONIST)

    def test_member_and_trainer_cannot_use_staff_pages(self):
        self.give_membership(5)
        for user in (self.member, self.trainer):
            self.client.force_login(user)
            for name in ("check_in", "record_payment", "desk_feed", "membership_list"):
                with self.subTest(role=user.role, page=name):
                    self.assertEqual(self.client.get(reverse(name)).status_code, 403)
            self.assertEqual(self.pay().status_code, 403)
            self.client.post(reverse("check_in"), {"code": self.member.email})
            self.client.post(reverse("home"), {"code": self.member.email})
        self.assertEqual(Payment.objects.count(), 0)
        self.assertEqual(CheckIn.objects.count(), 0)

    # Giving the role

    def test_admin_can_add_a_receptionist(self):
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("user_create")), '<option value="RECEPTIONIST">Receptionist</option>')
        self.client.post(
            reverse("user_create"),
            {
                "email": "nour@nabd.test",
                "first_name": "Nour",
                "last_name": "Adel",
                "phone": "01000000000",
                "role": "RECEPTIONIST",
                "password1": PASSWORD,
                "password2": PASSWORD,
            },
        )
        self.assertEqual(User.objects.get(email="nour@nabd.test").role, User.Role.RECEPTIONIST)
        self.client.logout()
        login = self.client.post(reverse("login"), {"username": "nour@nabd.test", "password": PASSWORD})
        self.assertRedirects(login, reverse("home"))

    def test_admin_can_change_a_user_to_receptionist(self):
        self.client.force_login(self.admin)
        self.client.post(
            reverse("user_edit", args=[self.trainer.pk]), {"role": "RECEPTIONIST", "is_active": "on"}
        )
        self.trainer.refresh_from_db()
        self.assertEqual(self.trainer.role, User.Role.RECEPTIONIST)

    # Check-in

    def test_receptionist_checks_in_a_member_on_both_pages(self):
        self.give_membership(5)
        for name in ("check_in", "home"):
            with self.subTest(page=name):
                response = self.client.post(reverse(name), {"code": self.member.email})
                self.assertContains(response, "Access Granted")
                self.assertEqual(CheckIn.objects.first().recorded_by, self.receptionist)
        self.assertEqual(CheckIn.objects.count(), 2)

    def test_denied_member_on_the_home_page_gets_a_payment_link(self):
        self.give_membership(-1)
        response = self.client.post(reverse("home"), {"code": str(self.member.pk)})
        self.assertContains(response, "Access Denied")
        self.assertContains(response, 'class="btn btn-quiet beat-pay"')
        self.assertEqual(CheckIn.objects.count(), 0)

    # Home page

    def test_home_page_shows_the_desk_and_no_admin_links(self):
        response = self.client.get(reverse("home"))
        self.assertContains(response, "Today at the Desk")
        self.assertNotContains(response, "Revenue")
        for name in ("admin_panel", "user_list", "promo_code_list", "plan_list"):
            with self.subTest(link=name):
                self.assertNotContains(response, f'href="{reverse(name)}"')
        for name in ("check_in", "record_payment", "membership_list"):
            with self.subTest(link=name):
                self.assertContains(response, f'href="{reverse(name)}"')

    def test_not_paid_list_has_new_and_expired_members_only(self):
        expired = self.make_user("omar@nabd.test", User.Role.MEMBER)
        current = self.make_user("dina@nabd.test", User.Role.MEMBER)
        ends_today = self.make_user("ziad@nabd.test", User.Role.MEMBER)
        self.make_user("left@nabd.test", User.Role.MEMBER, is_active=False)
        self.give_membership(-3, expired)
        self.give_membership(10, current)
        self.give_membership(0, ends_today)
        response = self.client.get(reverse("home"))
        self.assertEqual(list(response.context["unpaid"]), [self.member, expired])
        self.assertContains(response, "No plan yet")

    def test_feed_mixes_check_ins_and_payments_of_today_newest_first(self):
        now = timezone.now()
        membership = self.give_membership(5)
        self.pay(membership.end_date.isoformat())
        CheckIn.objects.create(member=self.member, checked_at=now - timedelta(days=1))
        CheckIn.objects.create(member=self.member, checked_at=timezone.now())
        response = self.client.get(reverse("desk_feed"))
        self.assertEqual([row["amount"] for row in response.context["feed"]], [None, Decimal("600.00")])
        self.assertEqual(response.context["desk_stats"]["check_ins"], 1)
        self.assertEqual(response.context["desk_stats"]["payments"], 1)

    # Payments

    def test_receptionist_records_a_payment_for_a_new_member(self):
        response = self.pay()
        payment = Payment.objects.get()
        self.assertRedirects(response, f"{reverse('record_payment')}?paid={payment.pk}")
        self.assertEqual((payment.member, payment.plan, payment.amount), (self.member, self.quarterly, 1500))
        self.assertEqual(payment.membership.end_date, self.today + timedelta(days=90))
        self.assertContains(self.client.get(response["Location"]), "Payment Recorded")

    def test_expired_member_can_start_another_plan(self):
        old = self.give_membership(-3)
        self.pay(old.end_date.isoformat())
        old.refresh_from_db()
        self.assertEqual((old.plan, old.start_date), (self.quarterly, self.today))
        self.assertEqual(Payment.objects.get().amount, 1500)

    def test_current_member_is_renewed_on_the_same_plan(self):
        membership = self.give_membership(5)
        page = self.client.get(reverse("record_payment"), {"member": self.member.email})
        self.assertContains(page, "Renew and Record Payment")
        self.pay(membership.end_date.isoformat())
        membership.refresh_from_db()
        self.assertEqual(membership.plan, self.monthly)
        self.assertEqual(membership.end_date, self.today + timedelta(days=35))
        self.assertEqual(Payment.objects.get().amount, 600)

    def test_sending_the_same_payment_twice_records_it_once(self):
        membership = self.give_membership(5)
        seen = membership.end_date.isoformat()
        self.pay(seen)
        self.assertContains(self.pay(seen), "This membership changed after you opened the page")
        self.assertEqual(Payment.objects.count(), 1)

    def test_promo_code_is_used_once_and_lowers_the_amount(self):
        promo = PromoCode.objects.create(
            code="DESK10", discount_type="PERCENTAGE", discount_value="10", expiry_date=self.today, max_uses=1
        )
        self.pay(promo_code="desk10")
        promo.refresh_from_db()
        self.assertEqual(Payment.objects.get().amount, 1350)
        self.assertEqual(promo.used_count, 1)

    def test_bad_input_records_nothing(self):
        for changes in (
            {"member": "nobody@nabd.test"},
            {"member": self.trainer.pk},
            {"payment_method": "COINS"},
            {"plan": ""},
            {"promo_code": "NOPE"},
        ):
            with self.subTest(changes=changes):
                self.assertEqual(self.pay(**changes).status_code, 200)
        self.assertEqual(Payment.objects.count(), 0)
        self.assertEqual(Membership.objects.count(), 0)
