from datetime import time, timedelta

from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.test import RequestFactory, TestCase
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from health import urls as health_urls
from health.models import HealthResult, WeightEntry
from memberships import urls as membership_urls
from memberships.models import (
    Membership,
    MembershipPlan,
    Payment,
    PromoCode,
    TransferScreenshot,
)
from training import urls as training_urls
from training.models import (
    Booking,
    Exercise,
    GymClass,
    LiftLog,
    TrainerAssignment,
    TrainerProfile,
    WaitlistEntry,
    WeightLog,
    WorkoutPlan,
)

from . import urls as account_urls
from .models import TodoItem, User
from .permissions import admin_required, role_required, staff_required

PASSWORD = "test-pass-12345"

ADMIN = User.Role.ADMIN
TRAINER = User.Role.TRAINER
MEMBER = User.Role.MEMBER
RECEPTIONIST = User.Role.RECEPTIONIST


class RoleTests(TestCase):
    def test_user_model_has_four_roles(self):
        self.assertEqual(set(User.Role.values), {"ADMIN", "TRAINER", "MEMBER", "RECEPTIONIST"})

    def test_new_user_is_a_member(self):
        user = User.objects.create_user(email="mona@nabd.test", password=PASSWORD)
        user.refresh_from_db()
        self.assertEqual(user.role, MEMBER)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_create_superuser_makes_an_admin(self):
        user = User.objects.create_superuser(email="admin@nabd.test", password=PASSWORD)
        user.refresh_from_db()
        self.assertEqual(user.role, ADMIN)
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)


class RoleRequiredTests(TestCase):
    def open(self, user, *roles):
        @role_required(*roles)
        def page(request):
            return HttpResponse("opened")

        request = RequestFactory().get("/some-page/?tab=2")
        request.user = user
        return page(request)

    def test_anonymous_user_goes_to_login_with_next(self):
        response = self.open(AnonymousUser(), ADMIN)
        self.assertRedirects(
            response, f"{reverse('login')}?next=/some-page/%3Ftab%3D2", fetch_redirect_response=False
        )

    def test_wrong_role_is_denied(self):
        for role in (TRAINER, MEMBER):
            with self.subTest(role=role), self.assertRaises(PermissionDenied):
                self.open(User(role=role), ADMIN)

    def test_right_role_gets_through(self):
        self.assertEqual(self.open(User(role=ADMIN), ADMIN).content, b"opened")

    def test_accepts_more_than_one_role(self):
        for role in (ADMIN, TRAINER):
            with self.subTest(role=role):
                self.assertEqual(self.open(User(role=role), ADMIN, TRAINER).content, b"opened")
        with self.assertRaises(PermissionDenied):
            self.open(User(role=MEMBER), ADMIN, TRAINER)

    def test_staff_and_admin_checks(self):
        checks = [(staff_required, {ADMIN, RECEPTIONIST}), (admin_required, {ADMIN})]
        for check, allowed in checks:
            page = check(lambda request: HttpResponse("opened"))
            for role in User.Role:
                request = RequestFactory().get("/some-page/")
                request.user = User(role=role)
                with self.subTest(allowed=allowed, role=role.value):
                    if role in allowed:
                        self.assertEqual(page(request).content, b"opened")
                    else:
                        with self.assertRaises(PermissionDenied):
                            page(request)


class PageAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = cls.make_user("admin@nabd.test", ADMIN)
        cls.trainer = cls.make_user("coach@nabd.test", TRAINER)
        cls.member = cls.make_user("mona@nabd.test", MEMBER)
        cls.other_trainer = cls.make_user("samy@nabd.test", TRAINER)
        cls.other_member = cls.make_user("omar@nabd.test", MEMBER)
        cls.receptionist = cls.make_user("desk@nabd.test", RECEPTIONIST)
        cls.users = {
            ADMIN: cls.admin,
            TRAINER: cls.trainer,
            MEMBER: cls.member,
            RECEPTIONIST: cls.receptionist,
        }

        today = timezone.localdate()
        next_week = today + timedelta(days=7)
        profile = TrainerProfile.objects.create(user=cls.trainer, specialty="Strength")
        TrainerAssignment.objects.create(member=cls.member, trainer=cls.trainer)
        old_assignment = TrainerAssignment.objects.create(member=cls.other_member, trainer=cls.other_trainer)
        gym_class = GymClass.objects.create(
            trainer=cls.trainer,
            name="Morning Lift",
            day=GymClass.Day.values[next_week.weekday()],
            class_time=time(9, 0),
            duration_minutes=60,
            capacity=10,
        )
        booking = Booking.objects.create(member=cls.member, gym_class=gym_class, class_date=next_week)
        full_class = GymClass.objects.create(
            trainer=cls.trainer,
            name="Evening Boxing",
            day=gym_class.day,
            class_time=time(18, 0),
            duration_minutes=60,
            capacity=1,
        )
        Booking.objects.create(member=cls.other_member, gym_class=full_class, class_date=next_week)
        waitlist_entry = WaitlistEntry.objects.create(
            member=cls.member, gym_class=full_class, class_date=next_week + timedelta(days=7)
        )
        workout = WorkoutPlan.objects.create(member=cls.member, trainer=cls.trainer, title="Push Day")
        old_workout = WorkoutPlan.objects.create(member=cls.member, trainer=cls.trainer, title="Old Plan")
        exercise = Exercise.objects.create(
            name="Squat", muscle_group="quadriceps", equipment="barbell", level="beginner"
        )
        weight_log = WeightLog.objects.create(member=cls.member, weight_kg="80")
        lift_log = LiftLog.objects.create(member=cls.member, exercise="Squat", weight_kg="60")
        plan = MembershipPlan.objects.create(name="Monthly", duration_days=30, price="400.00")
        unused_plan = MembershipPlan.objects.create(name="Unused", duration_days=10, price="150.00")
        membership = Membership.subscribe(cls.member, plan)
        payment = Payment.objects.create(
            member=cls.member,
            membership=membership,
            plan=plan,
            amount=plan.price,
            payment_method=Payment.PaymentMethod.CASH,
        )
        TransferScreenshot.objects.create(
            payment=payment,
            image=b"paid",
            content_type="image/png",
        )
        cls.other_pending = Payment.objects.create(
            member=cls.other_member,
            plan=plan,
            amount=plan.price,
            status=Payment.Status.PENDING,
            payment_method=Payment.PaymentMethod.INSTAPAY,
        )
        cls.other_pending_two = Payment.objects.create(
            member=cls.other_member,
            plan=plan,
            amount=plan.price,
            status=Payment.Status.PENDING,
            payment_method=Payment.PaymentMethod.EWALLET,
        )
        TransferScreenshot.objects.create(
            payment=cls.other_pending,
            image=b"test",
            content_type="image/png",
        )
        TransferScreenshot.objects.create(
            payment=cls.other_pending_two,
            image=b"test",
            content_type="image/png",
        )
        cls.member_pending = Payment.objects.create(
            member=cls.member,
            plan=plan,
            amount=plan.price,
            status=Payment.Status.PENDING,
            payment_method=Payment.PaymentMethod.INSTAPAY,
        )
        promo = PromoCode.objects.create(
            code="WELCOME",
            discount_type=PromoCode.DiscountType.FIXED,
            discount_value="50",
            expiry_date=next_week,
            max_uses=5,
        )

        health_result = HealthResult(
            member=cls.member, sex="MAN", age=22, height_cm=180, weight_kg=80, activity="MODERATE", goal="LOSE_FAT"
        )
        health_result.calculate()
        health_result.save()
        health_weight = WeightEntry.objects.create(member=cls.member, weight_kg="80")

        # Page name, URL arguments, and the data to send when the page is POST only.
        cls.admin_pages = [
            ("admin_panel", [], None),
            ("user_list", [], None),
            ("user_edit", [cls.member.pk], None),
            ("user_create", [], None),
            ("assign_trainer", [], None),
            ("unassign_trainer", [old_assignment.pk], {}),
            ("exercise_create", [], None),
            ("exercise_edit", [exercise.pk], None),
            ("exercise_visibility", [], {"action": "show", "ids": [exercise.pk]}),
            ("old_lift_names", [], None),
            ("plan_create", [], None),
            ("plan_edit", [plan.pk], None),
            ("plan_delete", [unused_plan.pk], {}),
            ("promo_code_list", [], None),
            ("promo_code_create", [], None),
            ("promo_code_edit", [promo.pk], None),
            ("pending_payments", [], None),
            ("payment_approve", [cls.other_pending.pk], {}),
            ("payment_reject", [cls.other_pending.pk], {}),
        ]
        cls.staff_pages = [
            ("membership_list", [], None),
            ("check_in", [], None),
            ("record_payment", [], None),
            ("desk_feed", [], None),
        ]
        cls.trainer_pages = [
            ("edit_my_profile", [], None),
            ("my_members", [], None),
            ("class_create", [], None),
            ("class_edit", [gym_class.pk], None),
            ("member_workout_plans", [cls.member.pk], None),
            ("workout_plan_create", [cls.member.pk], None),
            ("workout_plan_edit", [workout.pk], None),
            ("workout_plan_delete", [old_workout.pk], {}),
            ("member_messages", [cls.member.pk], None),
        ]
        cls.member_pages = [
            ("my_workout_plan", [], None),
            ("book_class", [gym_class.pk], None),
            ("my_bookings", [], None),
            ("cancel_booking", [booking.pk], {}),
            ("join_waitlist", [full_class.pk], {"class_date": next_week.isoformat()}),
            ("leave_waitlist", [waitlist_entry.pk], {}),
            ("my_progress", [], None),
            ("my_messages", [], None),
            ("weight_log_delete", [weight_log.pk], {}),
            ("lift_log_delete", [lift_log.pk], {}),
            ("exercise_search", [], None),
            ("my_membership", [], None),
            ("subscribe", [], None),
            ("renew_membership", [], {"payment_method": "CASH"}),
            ("freeze_membership", [], None),
            ("payment_history", [], None),
            ("invoice_detail", [payment.pk], None),
            ("my_check_in", [], None),
            ("my_check_in_status", [], None),
            ("health_home", [], None),
            ("health_results", [], None),
            ("health_result", [health_result.pk], None),
            ("health_weight", [], None),
            ("health_target_save", [], {"target_kg": "75"}),
            ("health_weight_delete", [health_weight.pk], {}),
            ("payment_cancel", [cls.member_pending.pk], {}),
        ]
        cls.admin_and_trainer_pages = [
            ("health_member", [cls.member.pk], None),
            ("todo_add", [], {"title": "Call", "date": timezone.localdate().isoformat()}),
        ]
        cls.admin_and_member_pages = [
            ("payment_screenshot", [payment.pk], None),
        ]
        cls.upload_pages = [
            (
                "payment_upload",
                [cls.member_pending.pk],
                {"image": SimpleUploadedFile(
                    "transfer.png",
                    b"not-a-real-image",
                    content_type="image/png",
                )},
            ),
        ]
        cls.todo = TodoItem.objects.create(
            owner=cls.trainer,
            title="Call",
            date=timezone.localdate(),
        )
        cls.todo_pages = [
            ("todo_edit", [cls.todo.pk], None),
            ("todo_tick", [cls.todo.pk], {}),
            ("todo_delete", [cls.todo.pk], {}),
        ]
        # These use login_required, so every role can open them.
        cls.shared_pages = [
            ("profile_edit", [], None),
            ("trainer_list", [], None),
            ("trainer_detail", [profile.pk], None),
            ("class_schedule", [], None),
            ("exercise_list", [], None),
            ("exercise_detail", [exercise.pk], None),
            ("plan_list", [], None),
        ]
        # These have no login check at all.
        cls.public_pages = [
            "home",
            "signup",
            "login",
            "logout",
            "paymob_webhook",
            "payment_return",
        ]

    @staticmethod
    def make_user(email, role):
        return User.objects.create_user(email=email, password=PASSWORD, role=role)

    def request(self, url, data):
        return self.client.get(url) if data is None else self.client.post(url, data)

    def check_pages(self, pages, allowed):
        login_page = reverse("login")
        # Blocked roles go first, because some allowed requests delete their object.
        roles = sorted(self.users, key=lambda role: role in allowed)
        for name, args, data in pages:
            url = reverse(name, args=args)
            with self.subTest(page=name, role="anonymous"):
                self.client.logout()
                self.assertRedirects(self.request(url, data), f"{login_page}?next={url}")
            for role in roles:
                with self.subTest(page=name, role=role.value):
                    self.client.force_login(self.users[role])
                    response = self.request(url, data)
                    if role not in allowed:
                        self.assertEqual(response.status_code, 403)
                        self.assertTemplateUsed(response, "403.html")
                    elif data is None:
                        self.assertEqual(response.status_code, 200)
                    else:
                        self.assertEqual(response.status_code, 302)
                        self.assertNotIn(login_page, response["Location"])

    def test_admin_pages(self):
        self.check_pages(self.admin_pages, [ADMIN])

    def test_staff_pages(self):
        self.check_pages(self.staff_pages, [ADMIN, RECEPTIONIST])

    def test_trainer_pages(self):
        self.check_pages(self.trainer_pages, [TRAINER])

    def test_member_pages(self):
        self.check_pages(self.member_pages, [MEMBER])

    def test_admin_and_trainer_pages(self):
        self.check_pages(self.admin_and_trainer_pages, [ADMIN, TRAINER])

    def test_admin_and_member_pages(self):
        self.check_pages(self.admin_and_member_pages, [ADMIN, MEMBER])

    def test_upload_pages(self):
        for role in (ADMIN, TRAINER, RECEPTIONIST):
            self.client.force_login(self.users[role])
            response = self.client.post(
                reverse("payment_upload", args=[self.member_pending.pk]),
                {"image": SimpleUploadedFile(
                    "transfer.png",
                    b"not-a-real-image",
                    content_type="image/png",
                )},
            )
            self.assertEqual(response.status_code, 403)
        self.client.force_login(self.other_member)
        response = self.client.post(
            reverse("payment_upload", args=[self.member_pending.pk]),
            {"image": SimpleUploadedFile(
                "transfer.png",
                b"not-a-real-image",
                content_type="image/png",
            )},
        )
        self.assertEqual(response.status_code, 404)

    def test_todo_pages(self):
        login_page = reverse("login")
        pages = self.todo_pages
        for name, args, data in pages:
            url = reverse(name, args=args)
            with self.subTest(page=name, role="anonymous"):
                self.client.logout()
                self.assertRedirects(
                    self.client.get(url) if data is None else self.client.post(url, data),
                    f"{login_page}?next={url}",
                    fetch_redirect_response=False,
                )
            for role in (MEMBER, RECEPTIONIST):
                with self.subTest(page=name, role=role.value):
                    self.client.force_login(self.users[role])
                    response = self.client.get(url) if data is None else self.client.post(url, data)
                    self.assertEqual(response.status_code, 403)
            for user in (self.admin, self.other_trainer):
                with self.subTest(page=name, user=user.email):
                    self.client.force_login(user)
                    response = self.client.get(url) if data is None else self.client.post(url, data)
                    self.assertEqual(response.status_code, 404)
            with self.subTest(page=name, role="owner"):
                self.client.force_login(self.trainer)
                response = self.client.get(url) if data is None else self.client.post(url, data)
                self.assertEqual(response.status_code, 200 if data is None else 302)

    def test_pages_for_every_logged_in_user(self):
        self.check_pages(self.shared_pages, [ADMIN, TRAINER, MEMBER, RECEPTIONIST])

    def test_public_pages_open_for_everyone(self):
        for user in (None, *self.users.values()):
            for name in ("home", "signup", "login", "payment_return"):
                with self.subTest(page=name, user=str(user)):
                    self.client.logout()
                    if user:
                        self.client.force_login(user)
                    status = self.client.get(reverse(name)).status_code
                    if name == "payment_return":
                        self.assertEqual(status, 302)
                    else:
                        self.assertEqual(status, 200)

    # A new page must be added to one of the lists above, or this test fails.
    def test_every_page_is_in_a_list(self):
        patterns = (
            account_urls.urlpatterns
            + training_urls.urlpatterns
            + membership_urls.urlpatterns
            + health_urls.urlpatterns
        )
        checked = (
            self.admin_pages
            + self.staff_pages
            + self.trainer_pages
            + self.member_pages
            + self.admin_and_trainer_pages
            + self.admin_and_member_pages
            + self.upload_pages
            + self.shared_pages
            + self.todo_pages
        )
        names = [name for name, args, data in checked] + self.public_pages
        self.assertCountEqual(names, [pattern.name for pattern in patterns])

    # require_POST runs before the role check, so a GET gets a 405 and not a 403 or the login page.
    def test_post_only_pages_refuse_get(self):
        for name, args, data in self.admin_pages + self.trainer_pages + self.member_pages:
            if data is not None:
                with self.subTest(page=name):
                    self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 405)

    def test_right_role_cannot_open_the_objects_of_others(self):
        checked = (
            self.trainer_pages
            + self.member_pages
            + self.admin_and_trainer_pages
            + self.admin_and_member_pages
        )
        pages = {name: args for name, args, data in checked}
        checks = [
            (self.other_trainer, "class_edit"),
            (self.other_trainer, "member_workout_plans"),
            (self.other_trainer, "workout_plan_create"),
            (self.other_trainer, "workout_plan_edit"),
            (self.other_trainer, "member_messages"),
            (self.other_member, "invoice_detail"),
            (self.other_trainer, "health_member"),
            (self.other_member, "health_result"),
            (self.other_member, "payment_screenshot"),
        ]
        for user, name in checks:
            with self.subTest(page=name):
                self.client.force_login(user)
                self.assertEqual(self.client.get(reverse(name, args=pages[name])).status_code, 404)

    # The Django admin site checks is_staff, not the role.
    def test_django_admin_site_needs_is_staff(self):
        index = reverse("admin:index")
        for role, user in self.users.items():
            if role == RECEPTIONIST:
                continue
            with self.subTest(role=role.value):
                self.client.force_login(user)
                self.assertRedirects(self.client.get(index), f"{reverse('admin:login')}?next={index}")
        self.admin.is_staff = True
        self.admin.save()
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(index).status_code, 200)

    def test_receptionist_gets_403_in_the_django_admin_site(self):
        self.client.force_login(self.receptionist)
        for is_staff in (False, True):
            self.receptionist.is_staff = is_staff
            self.receptionist.save()
            for name in ("admin:index", "admin:login", "admin:accounts_user_changelist"):
                with self.subTest(page=name, is_staff=is_staff):
                    self.assertEqual(self.client.get(reverse(name)).status_code, 403)
