import tempfile
from datetime import timedelta
from io import BytesIO, StringIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from PIL import Image

from accounts.models import User
from memberships.models import CheckIn

from .models import Exercise, ExerciseImage, LiftLog, WeightLog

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

    def test_created_at_is_saved(self):
        before = timezone.now()
        self.post_weight("80", self.today - timedelta(days=3))
        self.post_lift("Squat", "80", self.today - timedelta(days=3))
        for log in (WeightLog.objects.get(), LiftLog.objects.get()):
            self.assertGreaterEqual(log.created_at, before)
            self.assertLessEqual(log.created_at, timezone.now())

    def test_history_is_sorted_by_date(self):
        for days in (5, 20, 1, 10):
            self.post_weight("80", self.today - timedelta(days=days))
            self.post_lift("Squat", "80", self.today - timedelta(days=days))
        response = self.client.get(reverse("my_progress"))
        dates = [entry["date"] for entry in response.context["logbook"]]
        self.assertEqual(len(dates), 8)
        self.assertEqual(dates, sorted(dates, reverse=True))

    def test_form_errors_keep_the_body_weight_tab_open(self):
        response = self.post_weight("5", self.today)
        self.assertEqual(response.context["active_form"], "weight")


class ExerciseLibraryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user(email="admin@nabd.test", password=PASSWORD, role=User.Role.ADMIN)
        cls.trainer = User.objects.create_user(email="coach@nabd.test", password=PASSWORD, role=User.Role.TRAINER)
        cls.member = User.objects.create_user(email="mona@nabd.test", password=PASSWORD, role=User.Role.MEMBER)
        cls.bench = cls.make_exercise("Barbell Bench Press", "chest", "barbell")
        cls.pose = cls.make_exercise("Child's Pose", "lower back", "body only")

    @staticmethod
    def make_exercise(name, muscle, equipment, **fields):
        return Exercise.objects.create(
            name=name, muscle_group=muscle, equipment=equipment, level="beginner", **fields
        )

    def form_data(self, **changes):
        data = {
            "name": "Paused Squat",
            "muscle_group": "quadriceps",
            "equipment": "barbell",
            "level": "beginner",
            "steps": "Squat down.\nWait.\nStand up.",
            "is_visible": "on",
        }
        data.update(changes)
        return data

    def post_lift(self, name, kg="60"):
        self.client.force_login(self.member)
        return self.client.post(
            reverse("my_progress"),
            {
                "kind": "lift",
                "lift-exercise": name,
                "lift-weight_kg": kg,
                "lift-date": timezone.localdate().isoformat(),
            },
        )

    def test_trainer_and_member_cannot_manage_exercises(self):
        for user in (self.trainer, self.member):
            self.client.force_login(user)
            edit = reverse("exercise_edit", args=[self.bench.pk])
            hide = {"action": "hide", "ids": [self.bench.pk]}
            self.assertEqual(self.client.get(reverse("exercise_create")).status_code, 403)
            self.assertEqual(self.client.post(reverse("exercise_create"), self.form_data()).status_code, 403)
            self.assertEqual(self.client.post(edit, self.form_data()).status_code, 403)
            self.assertEqual(self.client.post(reverse("exercise_visibility"), hide).status_code, 403)
            self.assertEqual(self.client.get(reverse("old_lift_names")).status_code, 403)
        self.assertEqual(Exercise.objects.count(), 2)
        self.bench.refresh_from_db()
        self.assertTrue(self.bench.is_visible)

    def test_everyone_logged_in_can_browse(self):
        for user in (self.admin, self.trainer, self.member):
            self.client.force_login(user)
            self.assertContains(self.client.get(reverse("exercise_list")), "Barbell Bench Press")
            detail = self.client.get(reverse("exercise_detail", args=[self.bench.pk]))
            self.assertContains(detail, "This exercise has no images or steps yet.")
        self.client.logout()
        self.assertEqual(self.client.get(reverse("exercise_list")).status_code, 302)

    def test_search_and_filters(self):
        self.client.force_login(self.member)
        for params in ({"q": "press BENCH"}, {"muscle": "chest"}, {"equipment": "barbell"}):
            page = self.client.get(reverse("exercise_list"), params).context["page"]
            self.assertEqual([exercise.name for exercise in page], ["Barbell Bench Press"])
        results = self.client.get(reverse("exercise_search"), {"q": "bench"}).json()["results"]
        self.assertEqual([item["name"] for item in results], ["Barbell Bench Press"])

    def test_admin_adds_and_edits_an_exercise(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("exercise_create"), self.form_data())
        exercise = Exercise.objects.get(name="Paused Squat")
        self.assertEqual(exercise.step_list, ["Squat down.", "Wait.", "Stand up."])
        self.client.post(reverse("exercise_edit", args=[exercise.pk]), self.form_data(name="Pause Squat"))
        exercise.refresh_from_db()
        self.assertEqual(exercise.name, "Pause Squat")
        response = self.client.post(reverse("exercise_create"), self.form_data(name="pause squat"))
        self.assertContains(response, "An exercise with this name already exists.")

    def test_admin_adds_and_removes_images(self):
        def picture(name):
            content = BytesIO()
            Image.new("RGB", (6, 4)).save(content, "PNG")
            return SimpleUploadedFile(name, content.getvalue(), content_type="image/png")

        self.client.force_login(self.admin)
        edit = reverse("exercise_edit", args=[self.bench.pk])
        data = self.form_data(name=self.bench.name)
        with tempfile.TemporaryDirectory() as folder, override_settings(MEDIA_ROOT=folder):
            self.client.post(edit, {**data, "new_images": [picture("a.png"), picture("b.png")]})
            first, second = self.bench.images.all()
            self.client.post(edit, {**data, "remove_images": [first.pk]})
            self.assertEqual(list(self.bench.images.all()), [second])
            bad = SimpleUploadedFile("c.png", b"not an image", content_type="image/png")
            self.client.post(edit, {**data, "new_images": [bad]})
            self.assertEqual(self.bench.images.count(), 1)

    def test_lift_links_to_the_library_or_keeps_the_typed_name(self):
        self.post_lift("barbell bench press")
        self.post_lift("Child's Pose")
        self.post_lift("coach circuit")
        links = {log.exercise: log.library_exercise for log in LiftLog.objects.all()}
        self.assertEqual(
            links, {"Barbell Bench Press": self.bench, "Child's Pose": self.pose, "Coach Circuit": None}
        )

    def test_hiding_an_exercise_keeps_old_lift_entries(self):
        ExerciseImage.objects.create(exercise=self.bench, static_path="exercises/test/0.jpg")
        self.post_lift("Barbell Bench Press")
        self.client.force_login(self.admin)
        self.client.post(reverse("exercise_visibility"), {"action": "hide", "ids": [self.bench.pk]})

        self.client.force_login(self.member)
        self.assertNotContains(self.client.get(reverse("exercise_list")), "Barbell Bench Press")
        detail = reverse("exercise_detail", args=[self.bench.pk])
        self.assertEqual(self.client.get(detail).status_code, 404)
        response = self.client.get(reverse("my_progress"))
        self.assertContains(response, "Barbell Bench Press")
        self.assertContains(response, "60.0 kg")
        self.assertNotContains(response, detail)
        self.assertEqual(LiftLog.objects.get().library_exercise, self.bench)

    def test_admin_matches_an_old_name(self):
        today = timezone.localdate()
        old = LiftLog.objects.create(member=self.member, exercise="Bench", weight_kg="50", date=today)
        self.post_lift("Barbell Bench Press")
        self.client.force_login(self.admin)
        page = reverse("old_lift_names")
        response = self.client.post(page, {"typed_name": "Bench", "library_name": "Nothing"})
        self.assertContains(response, "Pick an exercise from the library list.")
        self.client.post(page, {"typed_name": "Bench", "library_name": "Barbell Bench Press"})
        old.refresh_from_db()
        self.assertEqual((old.exercise, old.library_exercise), ("Bench", self.bench))

        self.client.force_login(self.member)
        response = self.client.get(reverse("my_progress"))
        self.assertEqual(len(response.context["chart"]["lifts"]["Barbell Bench Press"]), 2)
        self.assertContains(response, "Typed as Bench")


class LoadExercisesTests(TestCase):
    def test_loads_547_once_and_keeps_admin_changes(self):
        call_command("load_exercises", stdout=StringIO())
        self.assertEqual(Exercise.objects.count(), 547)
        images = ExerciseImage.objects.count()
        self.assertGreater(images, 1000)

        exercise = Exercise.objects.first()
        exercise.name = "Renamed By Admin"
        exercise.is_visible = False
        exercise.save()
        call_command("load_exercises", stdout=StringIO())
        self.assertEqual(Exercise.objects.count(), 547)
        self.assertEqual(ExerciseImage.objects.count(), images)
        exercise.refresh_from_db()
        self.assertEqual((exercise.name, exercise.is_visible), ("Renamed By Admin", False))
