"""Pauses (#47): what freezing and gaps between memberships record."""
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from memberships import streaks
from memberships.models import CheckIn, Membership, MembershipPause, MembershipPlan


PASSWORD = "Test-Pass-12345"


class PauseTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = User.objects.create_user(
            email="pauses@nabd.test",
            password=PASSWORD,
            role=User.Role.MEMBER,
        )
        cls.plan = MembershipPlan.objects.create(
            name="Monthly",
            duration_days=30,
            price=Decimal("600.00"),
        )

    def setUp(self):
        self.today = timezone.localdate()

    def give(self, start, end, **extra):
        return Membership.objects.create(
            member=self.member,
            plan=self.plan,
            start_date=self.today + timedelta(days=start),
            end_date=self.today + timedelta(days=end),
            **extra,
        )

    def check_in_on(self, day):
        moment = timezone.make_aware(datetime.combine(day, time(18, 0)))
        CheckIn.objects.create(member=self.member, checked_at=moment)

    def test_freeze_records_one_pause_covering_the_frozen_days(self):
        membership = self.give(-5, 25)
        membership.freeze(10)
        pause = MembershipPause.objects.get(membership=membership)
        self.assertEqual(pause.start_date, self.today)
        self.assertEqual(pause.end_date, self.today + timedelta(days=9))
        self.assertEqual((pause.end_date - pause.start_date).days + 1, 10)
        self.assertEqual(pause.end_date, membership.frozen_until - timedelta(days=1))

    def test_one_day_freeze_records_today_only(self):
        membership = self.give(-5, 25)
        membership.freeze(1)
        pause = membership.pauses.get()
        self.assertEqual(pause.start_date, self.today)
        self.assertEqual(pause.end_date, self.today)

    def test_refused_freeze_records_nothing(self):
        membership = self.give(-5, 25)
        for days in (0, 31):
            with self.assertRaises(ValidationError):
                membership.freeze(days)
        self.assertFalse(MembershipPause.objects.exists())

        membership.freeze(3)
        with self.assertRaises(ValidationError):
            membership.freeze(3)
        self.assertEqual(membership.pauses.count(), 1)

    def test_expired_freeze_records_nothing(self):
        membership = self.give(-40, -1)
        with self.assertRaises(ValidationError):
            membership.freeze(5)
        self.assertFalse(MembershipPause.objects.exists())

    def test_freezing_again_after_the_first_freeze_adds_a_second_pause(self):
        membership = self.give(-20, 10, frozen_until=self.today)
        MembershipPause.objects.create(
            membership=membership,
            start_date=self.today - timedelta(days=5),
            end_date=self.today - timedelta(days=1),
        )
        membership.freeze(4)
        pauses = list(membership.pauses.all())
        self.assertEqual(len(pauses), 2)
        self.assertEqual(pauses[0].end_date, self.today - timedelta(days=1))
        self.assertEqual(pauses[1].start_date, self.today)

    def test_freeze_page_records_the_pause(self):
        membership = self.give(-5, 25)
        self.client.force_login(self.member)
        self.client.post(reverse("freeze_membership"), {"days": "6"})
        pause = membership.pauses.get()
        self.assertEqual(pause.end_date, self.today + timedelta(days=5))

    def test_renewing_after_a_gap_records_the_gap(self):
        membership = self.give(-50, -10)
        membership.renew()
        pause = membership.pauses.get()
        self.assertEqual(pause.start_date, self.today - timedelta(days=9))
        self.assertEqual(pause.end_date, self.today - timedelta(days=1))

    def test_subscribing_again_after_a_gap_records_the_gap(self):
        self.give(-50, -3)
        membership = Membership.subscribe(self.member, self.plan)
        pause = membership.pauses.get()
        self.assertEqual(pause.start_date, self.today - timedelta(days=2))
        self.assertEqual(pause.end_date, self.today - timedelta(days=1))

    def test_no_gap_when_coming_back_the_day_after_expiry(self):
        membership = self.give(-31, -1)
        membership.renew()
        self.assertFalse(membership.pauses.exists())

    def test_renewing_a_current_membership_records_no_pause(self):
        membership = self.give(-5, 25)
        membership.renew()
        self.assertFalse(membership.pauses.exists())

    def test_first_subscribe_records_no_pause(self):
        membership = Membership.subscribe(self.member, self.plan)
        self.assertFalse(membership.pauses.exists())

    def test_pauses_go_with_the_membership(self):
        membership = self.give(-5, 25)
        membership.freeze(2)
        membership.delete()
        self.assertFalse(MembershipPause.objects.exists())

    def test_pause_text(self):
        membership = self.give(-5, 25)
        membership.freeze(2)
        text = str(membership.pauses.get())
        self.assertIn("paused", text)
        self.assertIn(str(self.today), text)

    def test_pause_days_are_counted_as_paused_for_streaks(self):
        membership = self.give(-10, 20)
        MembershipPause.objects.create(
            membership=membership,
            start_date=self.today - timedelta(days=5),
            end_date=self.today - timedelta(days=3),
        )
        attended, paused = streaks.attendance_days(self.member, self.today)
        self.assertEqual(
            paused,
            {self.today - timedelta(days=d) for d in (5, 4, 3)},
        )

    def test_future_part_of_a_pause_is_not_counted_yet(self):
        membership = self.give(-5, 25)
        membership.freeze(10)
        attended, paused = streaks.attendance_days(self.member, self.today)
        self.assertEqual(paused, {self.today})

    def test_freeze_does_not_break_a_streak(self):
        membership = self.give(-20, 20)
        first = self.today - timedelta(days=8)
        for offset in range(3):
            self.check_in_on(first + timedelta(days=offset))
        MembershipPause.objects.create(
            membership=membership,
            start_date=first + timedelta(days=3),
            end_date=self.today - timedelta(days=1),
        )
        attended, paused = streaks.attendance_days(self.member, self.today)
        self.assertEqual(streaks.attendance_streak(attended, paused, self.today), 3)

        MembershipPause.objects.all().delete()
        attended, paused = streaks.attendance_days(self.member, self.today)
        self.assertEqual(streaks.attendance_streak(attended, paused, self.today), 0)

    def test_days_after_expiry_count_as_paused(self):
        self.give(-40, -3)
        attended, paused = streaks.attendance_days(self.member, self.today)
        self.assertEqual(
            paused,
            {self.today - timedelta(days=d) for d in (2, 1, 0)},
        )