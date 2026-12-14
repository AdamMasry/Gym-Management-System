from datetime import time

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from accounts.models import User

from .models import GymClass

PASSWORD = "Test-Pass-12345"

DAY_LABELS = [
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
]


class ClassTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.trainer = cls.make_user("coach@nabd.test", User.Role.TRAINER, "Karim")
        cls.other_trainer = cls.make_user("sara@nabd.test", User.Role.TRAINER, "Sara")
        cls.member = cls.make_user("mona@nabd.test", User.Role.MEMBER, "Mona")
        cls.admin = cls.make_user("admin@nabd.test", User.Role.ADMIN, "Salma")

    @staticmethod
    def make_user(email, role, first_name):
        return User.objects.create_user(
            email=email,
            password=PASSWORD,
            role=role,
            first_name=first_name,
            last_name="Adel",
            phone="01000000000",
        )

    @staticmethod
    def make_class(trainer, name="Yoga", day=GymClass.Day.MONDAY, at=time(18, 0), capacity=10):
        return GymClass.objects.create(
            trainer=trainer,
            name=name,
            day=day,
            class_time=at,
            duration_minutes=60,
            capacity=capacity,
        )

    @staticmethod
    def class_data(**changes):
        data = {
            "name": "Spin",
            "day": GymClass.Day.TUESDAY,
            "class_time": "07:30",
            "duration_minutes": "45",
            "capacity": "12",
        }
        data.update(changes)
        return data

    def post_create(self, **changes):
        self.client.force_login(self.trainer)
        return self.client.post(reverse("class_create"), self.class_data(**changes))


class CreateClassTests(ClassTestCase):
    def test_01_trainer_creates_a_class(self):
        response = self.post_create()

        self.assertRedirects(response, reverse("class_schedule"))
        gym_class = GymClass.objects.get()
        self.assertEqual(gym_class.name, "Spin")
        self.assertEqual(gym_class.day, GymClass.Day.TUESDAY)
        self.assertEqual(gym_class.class_time, time(7, 30))
        self.assertEqual(gym_class.duration_minutes, 45)
        self.assertEqual(gym_class.capacity, 12)
        self.assertEqual(gym_class.trainer, self.trainer)

    def test_02_trainer_cannot_pick_another_trainer(self):
        self.post_create(trainer=self.other_trainer.pk)

        self.assertEqual(GymClass.objects.get().trainer, self.trainer)

    def test_03_zero_capacity_is_rejected(self):
        response = self.post_create(capacity="0")

        self.assertEqual(response.status_code, 200)
        self.assertIn("capacity", response.context["form"].errors)
        self.assertEqual(GymClass.objects.count(), 0)

    def test_04_negative_empty_and_text_capacity_are_rejected(self):
        for bad in ("-5", "", "many"):
            with self.subTest(capacity=bad):
                response = self.post_create(capacity=bad)

                self.assertEqual(response.status_code, 200)
                self.assertIn("capacity", response.context["form"].errors)
                self.assertEqual(GymClass.objects.count(), 0)

    def test_05_other_bad_fields_are_rejected(self):
        cases = [
            ("duration_minutes", "0"),
            ("name", ""),
            ("day", ""),
            ("class_time", ""),
        ]
        for field, bad in cases:
            with self.subTest(field=field):
                response = self.post_create(**{field: bad})

                self.assertEqual(response.status_code, 200)
                self.assertIn(field, response.context["form"].errors)
                self.assertEqual(GymClass.objects.count(), 0)

    def test_06_zero_capacity_is_rejected_by_the_model(self):
        gym_class = GymClass(
            trainer=self.trainer,
            name="Yoga",
            day=GymClass.Day.MONDAY,
            class_time=time(18, 0),
            duration_minutes=60,
            capacity=0,
        )

        with self.assertRaises(ValidationError) as caught:
            gym_class.full_clean()

        self.assertIn("capacity", caught.exception.error_dict)

    def test_07_capacity_of_one_is_accepted(self):
        response = self.post_create(capacity="1")

        self.assertRedirects(response, reverse("class_schedule"))
        self.assertEqual(GymClass.objects.get().capacity, 1)


class EditClassTests(ClassTestCase):
    def setUp(self):
        self.gym_class = self.make_class(self.trainer)
        self.url = reverse("class_edit", args=[self.gym_class.pk])

    def test_01_trainer_edits_their_own_class(self):
        self.client.force_login(self.trainer)

        response = self.client.post(
            self.url,
            self.class_data(name="Power Yoga", capacity="20"),
        )

        self.assertRedirects(response, reverse("class_schedule"))
        self.gym_class.refresh_from_db()
        self.assertEqual(self.gym_class.name, "Power Yoga")
        self.assertEqual(self.gym_class.capacity, 20)

    def test_02_editing_capacity_to_zero_is_rejected(self):
        self.client.force_login(self.trainer)

        response = self.client.post(self.url, self.class_data(capacity="0"))

        self.assertEqual(response.status_code, 200)
        self.assertIn("capacity", response.context["form"].errors)
        self.gym_class.refresh_from_db()
        self.assertEqual(self.gym_class.capacity, 10)

    def test_03_trainer_cannot_edit_another_trainers_class(self):
        self.client.force_login(self.other_trainer)

        get_response = self.client.get(self.url)
        post_response = self.client.post(self.url, self.class_data(name="Stolen"))

        self.assertEqual(get_response.status_code, 404)
        self.assertEqual(post_response.status_code, 404)
        self.gym_class.refresh_from_db()
        self.assertEqual(self.gym_class.name, "Yoga")

    def test_04_member_and_admin_cannot_create_or_edit(self):
        urls = [reverse("class_create"), self.url]

        for user in (self.member, self.admin):
            self.client.force_login(user)
            for url in urls:
                with self.subTest(user=user.role, url=url):
                    self.assertEqual(self.client.get(url).status_code, 403)
                    self.assertEqual(
                        self.client.post(url, self.class_data()).status_code,
                        403,
                    )

        self.gym_class.refresh_from_db()
        self.assertEqual(self.gym_class.name, "Yoga")
        self.assertEqual(GymClass.objects.count(), 1)

    def test_05_guest_is_sent_to_login(self):
        for url in (reverse("class_create"), self.url):
            with self.subTest(url=url):
                for response in (
                    self.client.get(url),
                    self.client.post(url, self.class_data()),
                ):
                    self.assertEqual(response.status_code, 302)
                    self.assertIn(reverse("login"), response.url)


class ScheduleTests(ClassTestCase):
    def groups(self, user):
        self.client.force_login(user)
        response = self.client.get(reverse("class_schedule"))
        self.assertEqual(response.status_code, 200)
        return {
            group["day"]: list(group["classes"])
            for group in response.context["day_groups"]
        }

    def test_01_guest_is_sent_to_login(self):
        response = self.client.get(reverse("class_schedule"))

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)

    def test_02_every_role_can_open_the_schedule(self):
        for user in (self.member, self.trainer, self.admin):
            with self.subTest(role=user.role):
                self.client.force_login(user)
                response = self.client.get(reverse("class_schedule"))

                self.assertEqual(response.status_code, 200)

    def test_03_all_seven_days_show_even_when_empty(self):
        self.client.force_login(self.member)

        response = self.client.get(reverse("class_schedule"))

        labels = [group["day"] for group in response.context["day_groups"]]
        self.assertEqual(labels, DAY_LABELS)
        for group in response.context["day_groups"]:
            self.assertEqual(list(group["classes"]), [])

    def test_04_classes_sit_under_their_own_day(self):
        monday = self.make_class(self.trainer, "Yoga", GymClass.Day.MONDAY)
        tuesday = self.make_class(self.other_trainer, "Spin", GymClass.Day.TUESDAY)

        groups = self.groups(self.member)

        self.assertEqual(groups["Monday"], [monday])
        self.assertEqual(groups["Tuesday"], [tuesday])
        self.assertEqual(groups["Wednesday"], [])

    def test_05_classes_in_a_day_are_in_time_order(self):
        evening = self.make_class(self.trainer, "Evening", at=time(19, 0))
        morning = self.make_class(self.trainer, "Morning", at=time(7, 0))
        noon = self.make_class(self.other_trainer, "Noon", at=time(12, 0))

        groups = self.groups(self.member)

        self.assertEqual(groups["Monday"], [morning, noon, evening])

    def test_06_classes_of_every_trainer_are_shown(self):
        mine = self.make_class(self.trainer, "Mine", GymClass.Day.FRIDAY)
        theirs = self.make_class(self.other_trainer, "Theirs", GymClass.Day.FRIDAY)

        groups = self.groups(self.trainer)

        self.assertCountEqual(groups["Friday"], [mine, theirs])

    def test_07_edit_link_is_only_for_the_owning_trainer(self):
        mine = self.make_class(self.trainer, "Mine")
        theirs = self.make_class(self.other_trainer, "Theirs")
        self.client.force_login(self.trainer)

        content = self.client.get(reverse("class_schedule")).content.decode()

        self.assertIn(reverse("class_edit", args=[mine.pk]), content)
        self.assertNotIn(reverse("class_edit", args=[theirs.pk]), content)

    def test_08_book_link_is_only_for_members(self):
        gym_class = self.make_class(self.trainer)
        book_url = reverse("book_class", args=[gym_class.pk])
        edit_url = reverse("class_edit", args=[gym_class.pk])

        self.client.force_login(self.member)
        member_page = self.client.get(reverse("class_schedule")).content.decode()
        self.assertIn(book_url, member_page)
        self.assertNotIn(edit_url, member_page)

        for user in (self.trainer, self.admin):
            with self.subTest(role=user.role):
                self.client.force_login(user)
                page = self.client.get(reverse("class_schedule")).content.decode()

                self.assertNotIn(book_url, page)
