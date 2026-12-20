from datetime import datetime, time, timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from memberships.models import CheckIn, Membership, MembershipPlan

from .badges import BADGES, award_badges, badge_board
from .models import Badge

PASSWORD = "test-pass-12345"


class BadgeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.today = timezone.localdate()
        cls.member = User.objects.create_user(
            email="mona@nabd.test", password=PASSWORD, role=User.Role.MEMBER
        )
        cls.trainer = User.objects.create_user(
            email="coach@nabd.test", password=PASSWORD, role=User.Role.TRAINER
        )
        plan = MembershipPlan.objects.create(name="Yearly", duration_days=365, price="3000.00")
        Membership.objects.create(
            member=cls.member,
            plan=plan,
            start_date=cls.today - timedelta(days=200),
            end_date=cls.today + timedelta(days=165),
        )

    def day(self, days_ago):
        return self.today - timedelta(days=days_ago)

    def check_in_on(self, day):
        moment = timezone.make_aware(datetime.combine(day, time(18, 0)))
        CheckIn.objects.create(member=self.member, checked_at=moment)

    def visit(self, *days_ago):
        # Check in on each day and award badges as if it were that day.
        for days in days_ago:
            day = self.day(days)
            self.check_in_on(day)
            award_badges(self.member, today=day)

    def codes(self):
        return list(self.member.badges.values_list("code", flat=True))

    def test_reaching_a_milestone_twice_gives_one_badge(self):
        self.visit(20, 19, 18)
        self.assertEqual(self.codes().count("streak-3"), 1)

        # Two missed days in a row break the streak, then it is reached again.
        self.visit(15, 14, 13)
        self.assertEqual(badge_board(self.member, today=self.day(13))["streak"], 3)
        self.assertEqual(self.codes().count("streak-3"), 1)
        self.assertEqual(Badge.objects.filter(code="streak-3").count(), 1)

    def test_first_visit_badge_after_a_check_in(self):
        self.assertEqual(self.codes(), [])
        CheckIn.objects.create(member=self.member)
        self.assertEqual(self.codes(), ["visits-1"])

    def test_visit_milestones(self):
        # Every third day: two misses in a row break the streak, so it never reaches 3.
        self.visit(*range(40, 10, -3))
        self.assertCountEqual(self.codes(), ["visits-1", "visits-10"])

    def test_streak_milestones(self):
        self.visit(*range(30, 23, -1))
        self.assertIn("streak-3", self.codes())
        self.assertIn("streak-7", self.codes())
        self.assertNotIn("streak-14", self.codes())

    def test_awarding_again_adds_nothing(self):
        self.visit(5, 4, 3)
        before = Badge.objects.count()
        self.assertEqual(award_badges(self.member, today=self.day(3)), [])
        self.assertEqual(Badge.objects.count(), before)

    def test_member_sees_badges_on_profile(self):
        self.visit(2, 1, 0)
        self.client.force_login(self.member)
        response = self.client.get(reverse("profile_edit"))
        self.assertContains(response, "On a Roll")
        board = response.context["board"]
        self.assertEqual(board["earned_count"], 2)
        self.assertEqual(len(board["badges"]), len(BADGES))

    def test_other_roles_see_no_badges(self):
        self.client.force_login(self.trainer)
        response = self.client.get(reverse("profile_edit"))
        self.assertNotIn("board", response.context)
        self.assertNotContains(response, "Badges")
