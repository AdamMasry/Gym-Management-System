import time
from datetime import timedelta
from unittest import mock

from django.core import signing
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from django.utils.dateformat import format as format_date

from accounts.models import User

from . import checkin
from .models import CheckIn, Membership, MembershipPlan

PASSWORD = "test-pass-12345"


class CheckInTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = User.objects.create_user(
            email="desk@nabd.test",
            password=PASSWORD,
            role=User.Role.ADMIN,
            first_name="Salma",
            last_name="Reda",
        )
        cls.member = User.objects.create_user(
            email="laila@nabd.test",
            password=PASSWORD,
            role=User.Role.MEMBER,
            first_name="Laila",
            last_name="Hassan",
        )
        cls.plan = MembershipPlan.objects.create(
            name="Quarterly",
            duration_days=90,
            price="900.00",
        )
        cls.membership = cls.give_membership(cls.member, start=-4, end=86)

    @classmethod
    def give_membership(cls, member, start, end, frozen_until=None):
        today = timezone.localdate()
        return Membership.objects.create(
            member=member,
            plan=cls.plan,
            start_date=today + timedelta(days=start),
            end_date=today + timedelta(days=end),
            frozen_until=(
                today + timedelta(days=frozen_until)
                if frozen_until is not None
                else None
            ),
        )

    def new_member(self, email):
        return User.objects.create_user(
            email=email,
            password=PASSWORD,
            role=User.Role.MEMBER,
        )

    def staff_post(self, code):
        self.client.force_login(self.staff)
        return self.client.post(reverse("check_in"), {"code": code})

    def test_01_staff_checks_in_valid_member_by_email(self):
        before = timezone.now()
        response = self.staff_post("LAILA@nabd.test")

        self.assertContains(response, "Access Granted")
        record = CheckIn.objects.get()
        self.assertEqual(record.member, self.member)
        self.assertEqual(record.recorded_by, self.staff)
        self.assertGreaterEqual(record.checked_at, before)
        local_time = timezone.localtime(record.checked_at).strftime("%H:%M")
        self.assertContains(response, f"Checked in at {local_time}")

    def test_02_staff_checks_in_member_by_id(self):
        response = self.staff_post(str(self.member.pk))

        self.assertContains(response, "Access Granted")
        self.assertEqual(CheckIn.objects.filter(member=self.member).count(), 1)

    def test_03_member_gets_403_and_guest_goes_to_login(self):
        self.client.force_login(self.member)
        self.assertEqual(self.client.get(reverse("check_in")).status_code, 403)

        self.client.logout()
        response = self.client.get(reverse("check_in"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])

    def test_04_expired_member_is_denied_with_expiry_date(self):
        member = self.new_member("omar@nabd.test")
        membership = self.give_membership(member, start=-93, end=-3)

        response = self.staff_post(member.email)

        end_text = format_date(membership.end_date, "M j, Y")
        self.assertContains(response, "Access Denied")
        self.assertContains(response, f"Membership expired on {end_text}")
        self.assertFalse(CheckIn.objects.exists())

    def test_05_frozen_member_is_let_in_and_freeze_ends(self):
        member = self.new_member("nour@nabd.test")
        self.give_membership(member, start=-10, end=40, frozen_until=6)

        response = self.staff_post(member.email)

        self.assertContains(response, "Access Granted")
        self.assertContains(response, "Freeze ended today")
        membership = Membership.objects.get(member=member)
        today = timezone.localdate()
        self.assertIsNone(membership.frozen_until)
        self.assertEqual(membership.end_date, today + timedelta(days=34))
        self.assertEqual(membership.status, Membership.Status.ACTIVE)
        self.assertEqual(CheckIn.objects.filter(member=member).count(), 1)

    def test_06_member_without_membership_is_denied(self):
        member = self.new_member("karim@nabd.test")

        response = self.staff_post(member.email)

        self.assertContains(response, "Access Denied")
        self.assertContains(response, "No membership")
        self.assertFalse(CheckIn.objects.exists())

    def test_07_each_code_identifies_its_own_member_only(self):
        other = self.new_member("mariam@nabd.test")

        code_one = checkin.make_code(self.member)
        code_two = checkin.make_code(other)

        self.assertNotEqual(code_one, code_two)
        self.assertEqual(checkin.read_code(code_one), self.member.pk)
        self.assertEqual(checkin.read_code(code_two), other.pk)

    def test_08_changed_code_and_old_code_are_rejected(self):
        code = checkin.make_code(self.member)
        changed = ("y" if code[0] == "x" else "x") + code[1:]
        with self.assertRaises(signing.BadSignature):
            checkin.read_code(changed)

        response = self.staff_post(changed)
        self.assertContains(response, "Invalid code")

        eleven_minutes_ago = time.time() - 11 * 60
        with mock.patch("django.core.signing.time.time", return_value=eleven_minutes_ago):
            old_code = checkin.make_code(self.member)
        with self.assertRaises(signing.SignatureExpired):
            checkin.read_code(old_code)

        response = self.staff_post(old_code)
        self.assertContains(response, "Code expired")
        self.assertFalse(CheckIn.objects.exists())

    def test_09_signed_code_works_end_to_end(self):
        response = self.staff_post(checkin.make_code(self.member))

        self.assertContains(response, "Access Granted")
        self.assertContains(response, "Laila Hassan")
        self.assertEqual(CheckIn.objects.filter(member=self.member).count(), 1)

    def test_10_member_qr_page_has_svg_and_staff_cannot_open_it(self):
        self.client.force_login(self.member)
        response = self.client.get(reverse("my_check_in"))
        self.assertContains(response, "<svg")
        self.assertNotContains(response, "<?xml")
        self.assertContains(response, "Member ID")

        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse("my_check_in")).status_code, 403)

    def test_11_status_endpoint_returns_time_only_after_check_in(self):
        self.client.force_login(self.member)
        url = reverse("my_check_in_status")

        self.assertEqual(self.client.get(url).json(), {"checked_in_at": None})

        record = CheckIn.objects.create(member=self.member, recorded_by=self.staff)
        expected = timezone.localtime(record.checked_at).strftime("%H:%M")
        self.assertEqual(self.client.get(url).json(), {"checked_in_at": expected})

    def test_12_member_home_shows_check_in_button(self):
        self.client.force_login(self.member)
        response = self.client.get(reverse("home"))

        self.assertContains(response, reverse("my_check_in"))

    def test_13_other_qr_code_like_a_menu_is_denied_as_invalid(self):
        response = self.staff_post("https://cafe.example.com/menu")

        self.assertContains(response, "Access Denied")
        self.assertContains(response, "Invalid code, this is not a Nabd check-in code")
        self.assertFalse(CheckIn.objects.exists())

    def test_14_recent_check_ins_show_today_only(self):
        old_member = self.new_member("yesterday@nabd.test")
        CheckIn.objects.create(
            member=old_member,
            recorded_by=self.staff,
            checked_at=timezone.now() - timedelta(days=1),
        )
        CheckIn.objects.create(member=self.member, recorded_by=self.staff)

        self.client.force_login(self.staff)
        response = self.client.get(reverse("check_in"))

        self.assertContains(response, "Laila Hassan")
        self.assertNotContains(response, "yesterday@nabd.test")
