from datetime import timedelta

from django.test import TestCase
from django.urls import reverse

from accounts.models import User


class HomeCalendarTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = User.objects.create_user(
            email="calendar-member@nabd.test",
            password="test-pass-12345",
            role=User.Role.MEMBER,
        )
        cls.trainer = User.objects.create_user(
            email="calendar-trainer@nabd.test",
            password="test-pass-12345",
            role=User.Role.TRAINER,
        )
        cls.admin = User.objects.create_user(
            email="calendar-admin@nabd.test",
            password="test-pass-12345",
            role=User.Role.ADMIN,
        )
        cls.receptionist = User.objects.create_user(
            email="calendar-desk@nabd.test",
            password="test-pass-12345",
            role=User.Role.RECEPTIONIST,
        )

    def test_member_trainer_and_admin_get_calendar(self):
        for user in (self.member, self.trainer, self.admin):
            with self.subTest(role=user.role):
                self.client.force_login(user)
                response = self.client.get(reverse("home"))
                self.assertEqual(response.status_code, 200)
                self.assertIn("cal", response.context)

    def test_receptionist_has_no_calendar(self):
        self.client.force_login(self.receptionist)
        response = self.client.get(reverse("home"))
        self.assertNotIn("cal", response.context)

    def test_bad_calendar_values_return_200(self):
        self.client.force_login(self.member)
        for query in ("month=abc", "month=0000-00", "day=2026-99-99"):
            with self.subTest(query=query):
                response = self.client.get(f"{reverse('home')}?{query}")
                self.assertEqual(response.status_code, 200)

    def test_first_weekday_is_saturday(self):
        self.client.force_login(self.member)
        response = self.client.get(reverse("home"))
        weeks = response.context["cal"]["weeks"]
        first = weeks[0][0]["date"]
        self.assertEqual(first.weekday(), 5)
