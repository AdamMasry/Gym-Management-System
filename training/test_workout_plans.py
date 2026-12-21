"""Workout plans trainers write for their members (#17)."""
from django.test import TestCase
from django.urls import reverse

from accounts.models import User

from .models import PlanExercise, TrainerAssignment, WorkoutPlan


PASSWORD = "Test-Pass-12345"


def plan_post(title="Beginner strength", notes="", rows=(), existing=0, total=None):
    """Builds the POST data for the plan form and its exercise rows."""
    rows = list(rows)
    total = total if total is not None else max(len(rows), 3)
    data = {
        "title": title,
        "notes": notes,
        "exercises-TOTAL_FORMS": str(total),
        "exercises-INITIAL_FORMS": str(existing),
        "exercises-MIN_NUM_FORMS": "1",
        "exercises-MAX_NUM_FORMS": "1000",
    }
    for index in range(total):
        row = rows[index] if index < len(rows) else {}
        for key in ("id", "name", "day", "sets", "reps", "DELETE"):
            if key in row:
                data[f"exercises-{index}-{key}"] = row[key]
    return data


class WorkoutPlanTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        def user(email, role, first):
            return User.objects.create_user(
                email=email, password=PASSWORD, role=role, first_name=first, last_name="Adel",
            )

        cls.trainer = user("youssef@nabd.test", User.Role.TRAINER, "Youssef")
        cls.other_trainer = user("hana@nabd.test", User.Role.TRAINER, "Hana")
        cls.member = user("mona@nabd.test", User.Role.MEMBER, "Mona")
        cls.stranger = user("omar@nabd.test", User.Role.MEMBER, "Omar")
        TrainerAssignment.objects.create(member=cls.member, trainer=cls.trainer)

    def setUp(self):
        self.client.force_login(self.trainer)

    def create(self, title="Beginner strength", rows=None, notes=""):
        rows = rows or [
            {"name": "Back squat", "day": "MON", "sets": "5", "reps": "5"},
            {"name": "Bench press", "day": "MON", "sets": "5", "reps": "5"},
            {"name": "Deadlift", "day": "THU", "sets": "3", "reps": "5"},
        ]
        return self.client.post(
            reverse("workout_plan_create", args=[self.member.pk]),
            plan_post(title=title, notes=notes, rows=rows),
        )

    def test_trainer_writes_a_plan_with_exercises(self):
        response = self.create(notes="Rest 2 minutes between sets.")
        self.assertRedirects(response, reverse("member_workout_plans", args=[self.member.pk]))
        plan = WorkoutPlan.objects.get()
        self.assertEqual(plan.member, self.member)
        self.assertEqual(plan.trainer, self.trainer)
        self.assertEqual(plan.notes, "Rest 2 minutes between sets.")
        self.assertEqual(
            list(plan.exercises.values_list("name", "day", "sets", "reps")),
            [("Back squat", "MON", 5, 5), ("Bench press", "MON", 5, 5), ("Deadlift", "THU", 3, 5)],
        )

    def test_empty_extra_rows_are_ignored(self):
        self.create(rows=[{"name": "Plank", "day": "WED", "sets": "3", "reps": "1"}])
        self.assertEqual(PlanExercise.objects.count(), 1)

    def test_a_plan_needs_at_least_one_exercise(self):
        response = self.client.post(
            reverse("workout_plan_create", args=[self.member.pk]), plan_post(rows=[]),
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["formset"].non_form_errors())
        self.assertFalse(WorkoutPlan.objects.exists())

    def test_title_is_required(self):
        response = self.client.post(
            reverse("workout_plan_create", args=[self.member.pk]),
            plan_post(title="", rows=[{"name": "Row", "day": "TUE", "sets": "3", "reps": "10"}]),
        )
        self.assertIn("title", response.context["form"].errors)
        self.assertFalse(WorkoutPlan.objects.exists())

    def test_sets_and_reps_must_be_at_least_one(self):
        response = self.client.post(
            reverse("workout_plan_create", args=[self.member.pk]),
            plan_post(rows=[{"name": "Row", "day": "TUE", "sets": "0", "reps": "0"}]),
        )
        errors = response.context["formset"].forms[0].errors
        self.assertIn("sets", errors)
        self.assertIn("reps", errors)
        self.assertFalse(WorkoutPlan.objects.exists())

    def test_exercise_day_must_be_a_weekday(self):
        response = self.client.post(
            reverse("workout_plan_create", args=[self.member.pk]),
            plan_post(rows=[{"name": "Row", "day": "XYZ", "sets": "3", "reps": "8"}]),
        )
        self.assertIn("day", response.context["formset"].forms[0].errors)

    def test_member_sees_newest_plan_grouped_by_day_in_week_order(self):
        self.create(title="Old plan")
        self.create(title="New plan", rows=[
            {"name": "Run", "day": "SUN", "sets": "1", "reps": "1"},
            {"name": "Pull-up", "day": "MON", "sets": "4", "reps": "8"},
            {"name": "Dip", "day": "MON", "sets": "4", "reps": "10"},
        ])
        WorkoutPlan.objects.filter(title="Old plan").update(created_at="2020-01-01T00:00:00Z")
        self.client.force_login(self.member)
        response = self.client.get(reverse("my_workout_plan"))
        self.assertEqual(response.context["plan"].title, "New plan")
        days = response.context["days"]
        self.assertEqual([d["day"] for d in days], ["Monday", "Sunday"])
        self.assertEqual([e.name for e in days[0]["exercises"]], ["Pull-up", "Dip"])
        self.assertContains(response, "by Youssef Adel")

    def test_member_without_a_trainer_or_plan_sees_why(self):
        self.client.force_login(self.stranger)
        response = self.client.get(reverse("my_workout_plan"))
        self.assertIsNone(response.context["plan"])
        self.assertContains(response, "You don't have a trainer yet")
        self.client.force_login(self.member)
        response = self.client.get(reverse("my_workout_plan"))
        self.assertContains(response, "hasn't written a plan")

    def test_trainer_page_shows_current_and_older_plans(self):
        self.create(title="First")
        self.create(title="Second")
        WorkoutPlan.objects.filter(title="First").update(created_at="2020-01-01T00:00:00Z")
        response = self.client.get(reverse("member_workout_plans", args=[self.member.pk]))
        self.assertEqual(response.context["current"].title, "Second")
        self.assertEqual([p.title for p in response.context["older_plans"]], ["First"])

    def test_trainer_edits_a_plan_changes_and_removes_exercises(self):
        self.create()
        plan = WorkoutPlan.objects.get()
        squat, bench, deadlift = plan.exercises.all()
        response = self.client.post(
            reverse("workout_plan_edit", args=[plan.pk]),
            plan_post(
                title="Strength, week 2",
                existing=3,
                total=4,
                rows=[
                    {"id": str(squat.pk), "name": "Back squat", "day": "MON", "sets": "5", "reps": "3"},
                    {"id": str(bench.pk), "name": "Bench press", "day": "MON", "sets": "5", "reps": "5", "DELETE": "on"},
                    {"id": str(deadlift.pk), "name": "Deadlift", "day": "FRI", "sets": "3", "reps": "5"},
                    {"name": "Overhead press", "day": "WED", "sets": "4", "reps": "6"},
                ],
            ),
        )
        self.assertRedirects(response, reverse("member_workout_plans", args=[self.member.pk]))
        plan.refresh_from_db()
        self.assertEqual(plan.title, "Strength, week 2")
        self.assertEqual(
            sorted(plan.exercises.values_list("name", "day", "reps")),
            [("Back squat", "MON", 3), ("Deadlift", "FRI", 5), ("Overhead press", "WED", 6)],
        )

    def test_trainer_deletes_a_plan(self):
        self.create()
        plan = WorkoutPlan.objects.get()
        response = self.client.post(reverse("workout_plan_delete", args=[plan.pk]))
        self.assertRedirects(response, reverse("member_workout_plans", args=[self.member.pk]))
        self.assertFalse(WorkoutPlan.objects.exists())
        self.assertFalse(PlanExercise.objects.exists())

    def test_other_trainers_cannot_reach_the_member_or_the_plan(self):
        self.create()
        plan = WorkoutPlan.objects.get()
        self.client.force_login(self.other_trainer)
        self.assertEqual(self.client.get(reverse("member_workout_plans", args=[self.member.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("workout_plan_delete", args=[plan.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("workout_plan_edit", args=[plan.pk])).status_code, 404)
        self.assertTrue(WorkoutPlan.objects.exists())

    def test_trainer_cannot_write_for_a_member_who_is_not_theirs(self):
        response = self.client.post(
            reverse("workout_plan_create", args=[self.stranger.pk]),
            plan_post(rows=[{"name": "Row", "day": "TUE", "sets": "3", "reps": "10"}]),
        )
        self.assertEqual(response.status_code, 404)
        self.assertFalse(WorkoutPlan.objects.exists())

    def test_new_trainer_takes_over_the_old_plans(self):
        self.create()
        TrainerAssignment.objects.filter(member=self.member).update(trainer=self.other_trainer)
        self.client.force_login(self.other_trainer)
        response = self.client.get(reverse("member_workout_plans", args=[self.member.pk]))
        self.assertEqual(response.context["current"].title, "Beginner strength")
        self.client.force_login(self.trainer)
        self.assertEqual(self.client.get(reverse("member_workout_plans", args=[self.member.pk])).status_code, 404)

    def test_plan_stays_when_the_trainer_account_is_removed(self):
        self.create()
        self.trainer.delete()
        plan = WorkoutPlan.objects.get()
        self.assertIsNone(plan.trainer)
        self.client.force_login(self.member)
        response = self.client.get(reverse("my_workout_plan"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "by your trainer")

    def test_members_only_see_their_own_plan(self):
        self.create()
        self.client.force_login(self.stranger)
        response = self.client.get(reverse("my_workout_plan"))
        self.assertIsNone(response.context["plan"])