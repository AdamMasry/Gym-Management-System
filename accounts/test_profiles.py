import tempfile
from io import BytesIO
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from PIL import Image

from .models import User

# Strong enough for the create user form: uppercase letter, number and special character.
PASSWORD = "Test-Pass-12345"


class UserTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = cls.make_user("admin@nabd.test", User.Role.ADMIN, "Salma")
        cls.trainer = cls.make_user("coach@nabd.test", User.Role.TRAINER, "Karim")
        cls.member = cls.make_user("mona@nabd.test", User.Role.MEMBER, "Mona")
        cls.other = cls.make_user("omar@nabd.test", User.Role.MEMBER, "Omar")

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

    def saved(self, user):
        """Every column of the user, read from the database."""
        return User.objects.filter(pk=user.pk).values().get()


class ProfileTests(UserTestCase):
    def form_data(self, **changes):
        data = {"first_name": "Nour", "last_name": "Hassan", "phone": "01111111111"}
        data.update(changes)
        return data

    def post_profile(self, **changes):
        return self.client.post(reverse("profile_edit"), self.form_data(**changes))

    def picture(self):
        content = BytesIO()
        Image.new("RGB", (6, 4)).save(content, "PNG")
        return SimpleUploadedFile("me.png", content.getvalue(), content_type="image/png")

    def test_every_role_can_update_only_their_own_profile(self):
        for user in (self.member, self.trainer, self.admin):
            with self.subTest(role=user.role):
                self.client.force_login(user)
                others = User.objects.exclude(pk=user.pk).order_by("pk")
                before = list(others.values())
                with tempfile.TemporaryDirectory() as folder, override_settings(MEDIA_ROOT=folder):
                    response = self.post_profile(photo=self.picture())
                    self.assertRedirects(response, reverse("home"))
                    user.refresh_from_db()
                    self.assertTrue(user.photo.name.startswith("profiles/"))
                    self.assertTrue(Path(folder, user.photo.name).is_file())
                self.assertEqual(
                    (user.first_name, user.last_name, user.phone), ("Nour", "Hassan", "01111111111")
                )
                self.assertEqual(list(others.all().values()), before)

    def test_profile_page_shows_the_logged_in_user(self):
        self.client.force_login(self.member)
        response = self.client.get(reverse("profile_edit"), {"pk": self.other.pk})
        self.assertEqual(response.context["form"].instance, self.member)
        self.assertNotContains(response, "Omar")

    def test_bad_photo_is_rejected(self):
        self.client.force_login(self.member)
        before = self.saved(self.member)
        bad = SimpleUploadedFile("me.png", b"not an image", content_type="image/png")
        with tempfile.TemporaryDirectory() as folder, override_settings(MEDIA_ROOT=folder):
            response = self.post_profile(photo=bad)
            self.assertEqual(list(Path(folder).iterdir()), [])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context["form"].errors), ["photo"])
        self.assertEqual(self.saved(self.member), before)

    def test_names_are_required(self):
        self.client.force_login(self.member)
        before = self.saved(self.member)
        for field in ("first_name", "last_name"):
            with self.subTest(field=field):
                response = self.post_profile(**{field: ""})
                self.assertEqual(list(response.context["form"].errors), [field])
                self.assertEqual(self.saved(self.member), before)

    def test_post_cannot_change_another_user(self):
        self.client.force_login(self.member)
        before = self.saved(self.other)
        self.client.post(
            f"{reverse('profile_edit')}?pk={self.other.pk}",
            self.form_data(id=self.other.pk, pk=self.other.pk, user=self.other.pk, email=self.other.email),
        )
        self.assertEqual(self.saved(self.other), before)
        self.member.refresh_from_db()
        self.assertEqual((self.member.first_name, self.member.email), ("Nour", "mona@nabd.test"))

    def test_post_cannot_change_own_role_or_access(self):
        self.client.force_login(self.member)
        self.post_profile(role="ADMIN", is_staff="on", is_superuser="on", is_active="")
        self.member.refresh_from_db()
        self.assertEqual(self.member.first_name, "Nour")
        self.assertEqual(self.member.role, User.Role.MEMBER)
        self.assertFalse(self.member.is_staff)
        self.assertFalse(self.member.is_superuser)
        self.assertTrue(self.member.is_active)

    def test_only_admins_can_edit_another_user(self):
        page = reverse("user_edit", args=[self.other.pk])
        data = self.form_data(role="ADMIN", is_active="on")
        before = self.saved(self.other)
        for user in (self.member, self.trainer):
            with self.subTest(role=user.role):
                self.client.force_login(user)
                self.assertEqual(self.client.get(page).status_code, 403)
                self.assertEqual(self.client.post(page, data).status_code, 403)
        self.client.logout()
        self.assertRedirects(self.client.post(page, data), f"{reverse('login')}?next={page}")
        self.assertEqual(self.saved(self.other), before)


class AdminUserTests(UserTestCase):
    def setUp(self):
        self.client.force_login(self.admin)

    def edit(self, user, **data):
        return self.client.post(reverse("user_edit", args=[user.pk]), data)

    def listed(self, **query):
        return list(self.client.get(reverse("user_list"), query).context["users"])

    def test_admin_lists_all_users(self):
        User.objects.filter(pk=self.other.pk).update(is_active=False)
        response = self.client.get(reverse("user_list"))
        for user in (self.admin, self.trainer, self.member, self.other):
            self.assertContains(response, user.email)
        self.assertContains(response, "Deactivated", count=1)

    def test_admin_filters_users_by_role(self):
        self.assertEqual(self.listed(role="ADMIN"), [self.admin])
        self.assertEqual(self.listed(role="TRAINER"), [self.trainer])
        self.assertEqual(self.listed(role="MEMBER"), [self.member, self.other])

    def test_unknown_role_filter_is_ignored(self):
        self.assertEqual(len(self.listed(role="BOSS")), 4)

    def test_admin_creates_a_user_with_a_role(self):
        response = self.client.post(
            reverse("user_create"),
            {
                "email": "new@nabd.test",
                "first_name": "Laila",
                "last_name": "Samy",
                "phone": "01222222222",
                "role": "TRAINER",
                "password1": PASSWORD,
                "password2": PASSWORD,
            },
        )
        self.assertRedirects(response, reverse("user_list"))
        user = User.objects.get(email="new@nabd.test")
        self.assertEqual(user.role, User.Role.TRAINER)
        self.assertTrue(user.check_password(PASSWORD))

    def test_admin_changes_the_role_of_another_user(self):
        response = self.edit(self.member, role="TRAINER", is_active="on")
        self.assertRedirects(response, reverse("user_list"))
        self.member.refresh_from_db()
        self.assertEqual(self.member.role, User.Role.TRAINER)
        self.assertTrue(self.member.is_active)

    def test_admin_deactivates_another_user(self):
        # An unticked checkbox is not sent, so there is no is_active here.
        response = self.edit(self.member, role="MEMBER")
        self.assertRedirects(response, reverse("user_list"))
        self.member.refresh_from_db()
        self.assertFalse(self.member.is_active)
        self.assertEqual(self.member.first_name, "Mona")

    def test_admin_cannot_change_their_own_role(self):
        response = self.edit(self.admin, role="MEMBER", is_active="on")
        self.assertContains(response, "You cannot change your own role.")
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.role, User.Role.ADMIN)

    def test_admin_cannot_deactivate_their_own_account(self):
        response = self.edit(self.admin, role="ADMIN")
        self.assertContains(response, "You cannot deactivate your own account.")
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)


class DeactivatedUserTests(UserTestCase):
    def deactivate(self, user):
        User.objects.filter(pk=user.pk).update(is_active=False)

    def log_in(self):
        return self.client.post(reverse("login"), {"username": self.member.email, "password": PASSWORD})

    def test_deactivated_user_cannot_log_in(self):
        # The same login works before, so only the deactivation can block it.
        self.assertRedirects(self.log_in(), reverse("home"))
        self.client.logout()

        self.deactivate(self.member)
        response = self.log_in()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].non_field_errors())
        self.assertContains(response, 'role="alert"')
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logged_in_user_loses_access_when_deactivated(self):
        page = reverse("my_membership")
        self.client.force_login(self.member)
        self.assertEqual(self.client.get(page).status_code, 200)
        self.deactivate(self.member)
        self.assertRedirects(self.client.get(page), f"{reverse('login')}?next={page}")
