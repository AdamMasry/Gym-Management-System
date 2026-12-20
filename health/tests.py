from datetime import timedelta
from decimal import Decimal

from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from training.models import TrainerAssignment

from .calculations import bmi, bmi_category, bmr, calculate, round_to
from .models import HealthResult, TargetWeight, WeightEntry

PASSWORD = "test-pass-12345"
NOTE = "These are estimates, not medical advice."

# The example from issue #51.
EXAMPLE = {
    "sex": "MAN",
    "age": 22,
    "height_cm": 180,
    "weight_kg": 80,
    "activity": "MODERATE",
    "goal": "LOSE_FAT",
}


class FormulaTests(SimpleTestCase):
    def test_example_man(self):
        self.assertEqual(
            calculate(**EXAMPLE),
            {
                "bmi": Decimal("24.7"),
                "bmr": 1820,
                "maintenance": 2821,
                "target": 2321,
                "protein_g": 144,
                "water_l": Decimal("2.8"),
            },
        )

    def test_women_use_their_own_bmr_formula(self):
        # 10 x 60 + 6.25 x 165 - 5 x 30 - 161
        self.assertEqual(bmr("WOMAN", 30, 165, 60), Decimal("1320.25"))

    def test_maintain_keeps_the_maintenance_calories(self):
        self.assertEqual(calculate(**{**EXAMPLE, "goal": "MAINTAIN"})["target"], 2821)

    def test_build_muscle_adds_300(self):
        self.assertEqual(calculate(**{**EXAMPLE, "goal": "BUILD_MUSCLE"})["target"], 3121)

    def test_each_activity_level_has_its_factor(self):
        # BMR is 1820 for the example man.
        expected = {"SITTING": 2184, "LIGHT": 2503, "MODERATE": 2821, "HARD": 3140, "VERY_HARD": 3458}
        for activity, maintenance in expected.items():
            with self.subTest(activity=activity):
                self.assertEqual(calculate(**{**EXAMPLE, "activity": activity})["maintenance"], maintenance)

    def test_bmi_categories_change_at_the_right_values(self):
        expected = {
            "18.4": "Underweight",
            "18.5": "Normal",
            "24.9": "Normal",
            "25.0": "Overweight",
            "29.9": "Overweight",
            "30.0": "Obese",
        }
        for value, category in expected.items():
            with self.subTest(bmi=value):
                self.assertEqual(bmi_category(Decimal(value)), category)

    def test_bmi_has_one_decimal(self):
        self.assertEqual(bmi(Decimal("60"), Decimal("165")), Decimal("22.0"))

    def test_halves_round_up(self):
        self.assertEqual(round_to("2.5"), 3)


class LimitTests(SimpleTestCase):
    def test_small_woman_gets_1200_and_not_1100(self):
        numbers = calculate(
            sex="WOMAN", age=41, height_cm=152, weight_kg=Decimal("74.9"), activity="SITTING", goal="LOSE_FAT"
        )
        self.assertEqual(numbers["maintenance"] - 500, 1100)
        self.assertEqual(numbers["target"], 1200)

    def test_men_never_go_below_1500(self):
        numbers = calculate(sex="MAN", age=70, height_cm=160, weight_kg=50, activity="SITTING", goal="LOSE_FAT")
        self.assertLess(numbers["maintenance"] - 500, 1500)
        self.assertEqual(numbers["target"], 1500)

    def test_lose_fat_has_no_target_under_18(self):
        for age, has_target in ((16, False), (17, False), (18, True)):
            with self.subTest(age=age):
                self.assertEqual(calculate(**{**EXAMPLE, "age": age})["target"] is not None, has_target)

    def test_other_goals_have_a_target_under_18(self):
        self.assertIsNotNone(calculate(**{**EXAMPLE, "age": 16, "goal": "MAINTAIN"})["target"])


class HealthTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = cls.make_user("mona@nabd.test", User.Role.MEMBER)
        cls.other_member = cls.make_user("omar@nabd.test", User.Role.MEMBER)
        cls.trainer = cls.make_user("coach@nabd.test", User.Role.TRAINER)
        cls.other_trainer = cls.make_user("samy@nabd.test", User.Role.TRAINER)
        cls.admin = cls.make_user("admin@nabd.test", User.Role.ADMIN)
        TrainerAssignment.objects.create(member=cls.member, trainer=cls.trainer)
        cls.today = timezone.localdate()

    @staticmethod
    def make_user(email, role):
        return User.objects.create_user(email=email, password=PASSWORD, role=role)

    @staticmethod
    def make_result(member, **changes):
        result = HealthResult(member=member, **{**EXAMPLE, **changes})
        result.calculate()
        result.save()
        return result

    def setUp(self):
        self.client.force_login(self.member)


class CalculatorTests(HealthTestCase):
    url = "/health/"

    def test_example_is_saved_and_shown(self):
        response = self.client.post(self.url, EXAMPLE, follow=True)
        result = HealthResult.objects.get()
        self.assertEqual(result.member, self.member)
        self.assertEqual(timezone.localdate(result.created_at), self.today)
        for page in (response, self.client.get(reverse("health_result", args=[result.pk]))):
            for text in ("24.7", "Normal", "1,820 kcal", "2,821 kcal", "2,321", "144", "2.8", NOTE):
                self.assertContains(page, text)

    def test_impossible_values_get_a_clear_message(self):
        checks = [
            ("height_cm", 20, "Height must be between 100 and 250 cm."),
            ("height_cm", 251, "Height must be between 100 and 250 cm."),
            ("weight_kg", 0, "Weight must be between 20 and 300 kg."),
            ("weight_kg", 301, "Weight must be between 20 and 300 kg."),
            ("age", 5, "Age must be between 10 and 100."),
            ("age", 101, "Age must be between 10 and 100."),
        ]
        for field, value, message in checks:
            with self.subTest(field=field, value=value):
                response = self.client.post(self.url, {**EXAMPLE, field: value})
                self.assertFormError(response.context["form"], field, message)
                self.assertContains(response, message)
        self.assertFalse(HealthResult.objects.exists())

    def test_limits_themselves_are_accepted(self):
        for values in ({"age": 10, "height_cm": 100, "weight_kg": 20}, {"age": 100, "height_cm": 250, "weight_kg": 300}):
            with self.subTest(values=values):
                self.assertRedirects(
                    self.client.post(self.url, {**EXAMPLE, **values}), f"{self.url}#result", fetch_redirect_response=False
                )
                self.assertContains(self.client.get(self.url), NOTE)

    def test_16_year_old_who_wants_to_lose_fat_is_sent_to_a_trainer(self):
        response = self.client.post(self.url, {**EXAMPLE, "age": 16}, follow=True)
        self.assertIsNone(HealthResult.objects.get().target)
        self.assertContains(response, "Ask a trainer")
        self.assertNotContains(response, "Daily Calories to")
        self.assertContains(response, NOTE)
        self.assertContains(self.client.get(reverse("health_results")), "No target")

    def test_under_18_sees_bmi_without_a_category(self):
        result = self.make_result(self.member, age=17)
        response = self.client.get(reverse("health_result", args=[result.pk]))
        self.assertContains(response, "24.7")
        self.assertContains(response, "BMI categories are for adults")
        self.assertNotContains(response, "Normal")

    def test_safe_minimum_is_explained(self):
        result = self.make_result(self.member, sex="WOMAN", age=41, height_cm=152, weight_kg=60, activity="SITTING")
        response = self.client.get(reverse("health_result", args=[result.pk]))
        self.assertContains(response, "1,200")
        self.assertContains(response, "Raised to the safe minimum")


class ResultListTests(HealthTestCase):
    def test_list_is_newest_first_and_only_shows_own_results(self):
        first = self.make_result(self.member)
        second = self.make_result(self.member, goal="MAINTAIN")
        self.make_result(self.other_member)
        response = self.client.get(reverse("health_results"))
        self.assertEqual(list(response.context["results"]), [second, first])

    def test_member_cannot_open_the_result_of_another_member(self):
        result = self.make_result(self.other_member)
        self.assertEqual(self.client.get(reverse("health_result", args=[result.pk])).status_code, 404)


class WeightLogTests(HealthTestCase):
    url = "/health/weight/"

    def add(self, weight_kg, date):
        return self.client.post(self.url, {"weight_kg": weight_kg, "date": date.isoformat()})

    def test_page_opens_with_no_entries_and_no_chart(self):
        response = self.client.get(self.url)
        self.assertContains(response, "No weight entries yet.")
        self.assertNotContains(response, "<canvas")

    def test_today_is_accepted_and_a_future_date_is_rejected(self):
        self.assertRedirects(self.add("80", self.today), self.url)
        response = self.add("79", self.today + timedelta(days=1))
        self.assertFormError(response.context["weight_form"], "date", "The date can't be in the future.")
        self.assertEqual(WeightEntry.objects.count(), 1)

    def test_second_entry_on_the_same_day_replaces_the_first(self):
        WeightEntry.objects.create(member=self.other_member, weight_kg="70", date=self.today)
        self.add("80", self.today)
        self.add("79.5", self.today)
        self.assertEqual(self.member.health_weights.get().weight_kg, Decimal("79.5"))
        self.assertEqual(self.other_member.health_weights.get().weight_kg, Decimal("70"))

    def test_impossible_weight_is_rejected(self):
        self.assertContains(self.add("0", self.today), "Weight must be between 20 and 300 kg.")
        self.assertFalse(WeightEntry.objects.exists())

    def test_three_entries_give_three_points_in_date_order(self):
        for weight, days_ago in (("80", 5), ("82", 20), ("79", 0)):
            self.add(weight, self.today - timedelta(days=days_ago))
        response = self.client.get(self.url)
        self.assertContains(response, "<canvas")
        self.assertEqual(
            response.context["chart"]["weights"],
            [
                {"date": (self.today - timedelta(days=20)).isoformat(), "kg": 82.0},
                {"date": (self.today - timedelta(days=5)).isoformat(), "kg": 80.0},
                {"date": self.today.isoformat(), "kg": 79.0},
            ],
        )

    def test_member_can_delete_only_their_own_entry(self):
        own = WeightEntry.objects.create(member=self.member, weight_kg="80")
        other = WeightEntry.objects.create(member=self.other_member, weight_kg="70")
        self.assertEqual(self.client.post(reverse("health_weight_delete", args=[other.pk])).status_code, 404)
        self.assertRedirects(self.client.post(reverse("health_weight_delete", args=[own.pk])), self.url)
        self.assertEqual(WeightEntry.objects.get(), other)


class TargetWeightTests(HealthTestCase):
    def save(self, value):
        return self.client.post(reverse("health_target_save"), {"target_kg": value})

    def test_target_is_saved_changed_and_removed(self):
        WeightEntry.objects.create(member=self.member, weight_kg="80")
        for value, expected in (("76", 76.0), ("75", 75.0), ("", None)):
            with self.subTest(value=value):
                self.save(value)
                response = self.client.get(reverse("health_weight"))
                self.assertEqual(response.context["chart"]["target"], expected)
        self.assertFalse(TargetWeight.objects.exists())

    def test_impossible_target_is_rejected(self):
        self.assertContains(self.save("5"), "Weight must be between 20 and 300 kg.")
        self.assertFalse(TargetWeight.objects.exists())

    def test_progress_works_for_losing_and_gaining(self):
        checks = [
            # first, latest, target, percent, left
            ("84", "80", "76", 50, 4),
            ("60", "63", "64", 75, 1),
            ("84", "75", "76", 100, 0),
            ("84", "86", "76", 0, 10),
            ("80", "80", "80", 100, 0),
            ("80", "83", "80", 0, 3),
        ]
        for first, latest, target, percent, left in checks:
            with self.subTest(first=first, latest=latest, target=target):
                WeightEntry.objects.all().delete()
                WeightEntry.objects.create(member=self.member, weight_kg=first, date=self.today - timedelta(days=9))
                WeightEntry.objects.create(member=self.member, weight_kg=latest)
                self.save(target)
                progress = self.client.get(reverse("health_weight")).context["progress"]
                self.assertEqual((progress["percent"], progress["left"]), (percent, left))


class AccessTests(HealthTestCase):
    def member_page(self, user):
        self.client.force_login(user)
        return self.client.get(reverse("health_member", args=[self.member.pk]))

    def test_logged_out_user_goes_to_login(self):
        self.client.logout()
        for url in ("/health/", f"/health/members/{self.member.pk}/"):
            with self.subTest(url=url):
                self.assertRedirects(self.client.get(url), f"/login/?next={url}")

    def test_member_can_open_the_calculator_and_sees_it_in_the_menu(self):
        self.assertContains(self.client.get("/"), 'href="/health/"')
        self.assertEqual(self.client.get("/health/").status_code, 200)

    def test_assigned_trainer_sees_latest_targets_and_chart_read_only(self):
        self.make_result(self.member, goal="MAINTAIN")
        self.make_result(self.member)
        WeightEntry.objects.create(member=self.member, weight_kg="80")
        response = self.member_page(self.trainer)
        self.assertContains(response, "2,321")
        self.assertContains(response, "<canvas")
        self.assertContains(response, NOTE)
        # The only form on the page is the log out button in the menu.
        self.assertContains(response, "<form", count=1)

    def test_unassigned_trainer_gets_404(self):
        self.assertEqual(self.member_page(self.other_trainer).status_code, 404)

    def test_admin_can_open_any_member(self):
        self.assertEqual(self.member_page(self.admin).status_code, 200)

    def test_member_cannot_open_the_trainer_view(self):
        self.assertEqual(self.member_page(self.member).status_code, 403)

    def test_only_members_have_a_health_page(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("health_member", args=[self.trainer.pk])).status_code, 404)

    def test_trainer_and_admin_lists_link_to_the_health_page(self):
        link = f'href="/health/members/{self.member.pk}/"'
        for user, page in ((self.trainer, "my_members"), (self.admin, "user_list")):
            with self.subTest(page=page):
                self.client.force_login(user)
                self.assertContains(self.client.get(reverse(page)), link)
