from django.test import TestCase
from django.urls import reverse

from .models import User

# Strong enough for the sign-up form: uppercase letter, number and special character.
PASSWORD = "Test-Pass-12345"


class SignUpTests(TestCase):
    def form_data(self, **changes):
        data = {
            "first_name": "Mona",
            "last_name": "Adel",
            "email": "mona@nabd.test",
            "phone": "01000000001",
            "password1": PASSWORD,
            "password2": PASSWORD,
        }
        data.update(changes)
        return data

    def sign_up(self, **changes):
        return self.client.post(reverse("signup"), self.form_data(**changes))

    def test_signup_page_opens(self):
        response = self.client.get(reverse("signup"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            list(response.context["form"].fields),
            ["first_name", "last_name", "email", "phone", "password1", "password2"],
        )

    def test_new_user_is_a_member_and_is_logged_in(self):
        response = self.sign_up()
        self.assertRedirects(response, reverse("home"))
        user = User.objects.get()
        self.assertEqual(user.role, User.Role.MEMBER)
        self.assertEqual(
            (user.first_name, user.last_name, user.email, user.phone),
            ("Mona", "Adel", "mona@nabd.test", "01000000001"),
        )
        self.assertEqual(self.client.session["_auth_user_id"], str(user.pk))

    def test_extra_fields_cannot_raise_the_role(self):
        self.sign_up(role="ADMIN", is_staff="on", is_superuser="on")
        user = User.objects.get()
        self.assertEqual(user.role, User.Role.MEMBER)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_password_is_stored_hashed(self):
        self.sign_up()
        user = User.objects.get()
        self.assertNotIn(PASSWORD, user.password)
        self.assertTrue(user.check_password(PASSWORD))

    def test_missing_fields_are_rejected(self):
        for field in ("first_name", "last_name", "email", "phone"):
            with self.subTest(field=field):
                response = self.sign_up(**{field: ""})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(list(response.context["form"].errors), [field])
        self.assertFalse(User.objects.exists())

    def test_different_passwords_are_rejected(self):
        response = self.sign_up(password2="Other-Pass-12345")
        self.assertEqual(list(response.context["form"].errors), ["password2"])
        self.assertFalse(User.objects.exists())

    def test_weak_passwords_are_rejected(self):
        weak_passwords = [
            ("Ab-1", "too short"),
            ("test-pass-12345", "at least one uppercase letter"),
            ("Test-Pass-Word", "at least one number"),
            ("TestPass12345", "at least one special character"),
            ("password", "too common"),
        ]
        for password, message in weak_passwords:
            with self.subTest(password=password):
                response = self.sign_up(password1=password, password2=password)
                self.assertContains(response, message)
        self.assertFalse(User.objects.exists())


class DuplicateEmailTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = User.objects.create_user(email="mona@nabd.test", password=PASSWORD)

    def sign_up(self, email):
        return self.client.post(
            reverse("signup"),
            {
                "first_name": "Omar",
                "last_name": "Samy",
                "email": email,
                "phone": "01000000002",
                "password1": PASSWORD,
                "password2": PASSWORD,
            },
        )

    def check_rejected(self, response):
        self.assertEqual(User.objects.count(), 1)
        self.assertContains(response, "An account with this email already exists.")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_duplicate_email_is_rejected(self):
        self.check_rejected(self.sign_up("mona@nabd.test"))

    def test_duplicate_email_with_uppercase_domain_is_rejected(self):
        self.check_rejected(self.sign_up("mona@NABD.TEST"))

    def test_duplicate_email_with_uppercase_name_is_rejected(self):
        self.check_rejected(self.sign_up("MONA@nabd.test"))


class LoginTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = User.objects.create_user(email="mona@nabd.test", password=PASSWORD)

    def log_in(self, email="mona@nabd.test", password=PASSWORD, query=""):
        return self.client.post(reverse("login") + query, {"username": email, "password": password})

    def test_login_page_opens(self):
        response = self.client.get(reverse("login"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "accounts/login.html")

    def test_login_goes_to_home(self):
        self.assertRedirects(self.log_in(), reverse("home"))
        self.assertEqual(self.client.session["_auth_user_id"], str(self.member.pk))

    def test_login_goes_to_the_next_page(self):
        profile = reverse("profile_edit")
        self.assertRedirects(self.log_in(query=f"?next={profile}"), profile)

    def test_wrong_password_or_email_cannot_log_in(self):
        for login in ({"password": "Wrong-Pass-12345"}, {"email": "nobody@nabd.test"}):
            with self.subTest(**login):
                response = self.log_in(**login)
                self.assertContains(response, "Please enter a correct email and password.")
                self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout(self):
        self.client.force_login(self.member)
        self.assertRedirects(self.client.post(reverse("logout")), reverse("login"))
        self.assertNotIn("_auth_user_id", self.client.session)
        profile = reverse("profile_edit")
        self.assertRedirects(self.client.get(profile), f"{reverse('login')}?next={profile}")


class AdminCreateUserTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user(email="admin@nabd.test", password=PASSWORD, role=User.Role.ADMIN)
        cls.member = User.objects.create_user(email="mona@nabd.test", password=PASSWORD)

    def test_duplicate_email_with_uppercase_name_is_rejected(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("user_create"),
            {
                "email": "MONA@nabd.test",
                "first_name": "Mona",
                "last_name": "Adel",
                "phone": "01000000003",
                "role": "MEMBER",
                "password1": PASSWORD,
                "password2": PASSWORD,
            },
        )
        # assertContains also checks for status 200.
        self.assertContains(response, "An account with this email already exists.")
        self.assertEqual(User.objects.filter(email__iexact="mona@nabd.test").count(), 1)
