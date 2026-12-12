from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from memberships.models import CheckIn

from .models import LiftLog, WeightLog

PASSWORD = "test-pass-12345"


class ProgressTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = User.objects.create_user(
            email="mona@nabd.test", password=PASSWORD, role=User.Role.MEMBER
        )
        cls.other = User.objects.create_user(
            email="omar@nabd.test", password=PASSWORD, role=User.Role.MEMBER
        )
        cls.trainer = User.objects.create_user(
            email="coach@nabd.test", password=PASSWORD, role=User.Role.TRAINER
        )

    def setUp(self):
        self.client.force_login(self.member)
        self.today = timezone.localdate()

    def post_weight(self, kg, date):
        return self.client.post(
            reverse("my_progress"),
            {"kind": "weight", "weight-weight_kg": kg, "weight-date": date.isoformat()},
        )

    def post_lift(self, exercise, kg, date):
        return self.client.post(
            reverse("my_progress"),
            {
                "kind": "lift",
                "lift-exercise": exercise,
                "lift-weight_kg": kg,
                "lift-date": date.isoformat(),
            },
        )

    def test_empty_page(self):
        response = self.client.get(reverse("my_progress"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No weight entries yet.")
        self.assertEqual(response.context["attendance"], 0)

    def test_log_weight_and_lift(self):
        self.assertRedirects(self.post_weight("82.5", self.today), reverse("my_progress"))
        self.assertRedirects(self.post_lift("  squat ", "80", self.today), reverse("my_progress"))
        self.assertEqual(WeightLog.objects.get().member, self.member)
        self.assertEqual(LiftLog.objects.get().exercise, "Squat")

    def test_weight_change_and_chart(self):
        self.post_weight("85", self.today - timedelta(days=30))
        self.post_weight("82.1", self.today)
        response = self.client.get(reverse("my_progress"))
        self.assertEqual(str(response.context["weight_change"]), "-2.9")
        self.assertEqual([p["kg"] for p in response.context["chart"]["weights"]], [85.0, 82.1])

    def test_rejects_future_date_and_bad_weight(self):
        self.post_weight("80", self.today + timedelta(days=1))
        self.post_lift("Squat", "-5", self.today)
        self.assertFalse(WeightLog.objects.exists())
        self.assertFalse(LiftLog.objects.exists())

    def test_counts_gym_check_ins(self):
        CheckIn.objects.create(member=self.member)
        CheckIn.objects.create(member=self.member)
        CheckIn.objects.create(member=self.other)
        response = self.client.get(reverse("my_progress"))
        self.assertEqual(response.context["attendance"], 2)

    def test_members_only_see_and_delete_their_own_logs(self):
        theirs = WeightLog.objects.create(member=self.other, weight_kg="70")
        mine = LiftLog.objects.create(member=self.member, exercise="Bench Press", weight_kg="50")
        self.assertNotContains(self.client.get(reverse("my_progress")), "70.0 kg")
        response = self.client.post(reverse("weight_log_delete", args=[theirs.pk]))
        self.assertEqual(response.status_code, 404)
        self.client.post(reverse("lift_log_delete", args=[mine.pk]))
        self.assertTrue(WeightLog.objects.filter(pk=theirs.pk).exists())
        self.assertFalse(LiftLog.objects.exists())

    def test_only_members_can_open_the_page(self):
        self.client.force_login(self.trainer)
        self.assertEqual(self.client.get(reverse("my_progress")).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("my_progress")).status_code, 302)
