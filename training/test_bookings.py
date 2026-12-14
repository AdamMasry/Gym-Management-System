from datetime import datetime, time, timedelta
from unittest import mock
from zoneinfo import ZoneInfo

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from memberships.models import Membership, MembershipPlan

from .models import Booking, GymClass

PASSWORD = "Test-Pass-12345"

# Every test runs at this moment: Wednesday 16 Dec 2026, 10:00 in Cairo.
NOW = datetime(2026, 12, 16, 10, 0, tzinfo=ZoneInfo("Africa/Cairo"))
TODAY = NOW.date()
NEXT_WEEK = TODAY + timedelta(days=7)


class BookingTestCase(TestCase):
    """Freezes the clock, so the 2 hour rule never depends on the real time."""

    @classmethod
    def setUpTestData(cls):
        cls.trainer = cls.make_user("coach@nabd.test", User.Role.TRAINER, "Karim")
        cls.admin = cls.make_user("admin@nabd.test", User.Role.ADMIN, "Salma")
        cls.plan = MembershipPlan.objects.create(
            name="Monthly",
            duration_days=30,
            price="500.00",
        )
        cls.member = cls.make_member("mona@nabd.test", "Mona")
        cls.other = cls.make_member("omar@nabd.test", "Omar")

    def setUp(self):
        patcher = mock.patch("django.utils.timezone.now", return_value=NOW)
        patcher.start()
        self.addCleanup(patcher.stop)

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

    @classmethod
    def make_member(cls, email, first_name, start=-5, end=25, frozen_until=None):
        member = cls.make_user(email, User.Role.MEMBER, first_name)
        cls.give_membership(member, start, end, frozen_until)
        return member

    @classmethod
    def give_membership(cls, member, start=-5, end=25, frozen_until=None):
        return Membership.objects.create(
            member=member,
            plan=cls.plan,
            start_date=TODAY + timedelta(days=start),
            end_date=TODAY + timedelta(days=end),
            frozen_until=(
                TODAY + timedelta(days=frozen_until)
                if frozen_until is not None
                else None
            ),
        )

    def make_class(self, name="Yoga", at=time(16, 0), duration=60, capacity=10,
                   day=GymClass.Day.WEDNESDAY):
        return GymClass.objects.create(
            trainer=self.trainer,
            name=name,
            day=day,
            class_time=at,
            duration_minutes=duration,
            capacity=capacity,
        )

    def book(self, user, gym_class, class_date=TODAY):
        self.client.force_login(user)
        return self.client.post(
            reverse("book_class", args=[gym_class.pk]),
            {"class_date": class_date.isoformat()},
        )

    def cancel(self, user, booking):
        self.client.force_login(user)
        return self.client.post(reverse("cancel_booking", args=[booking.pk]))

    @staticmethod
    def make_booking(member, gym_class, class_date=TODAY, status=Booking.Status.BOOKED):
        return Booking.objects.create(
            member=member,
            gym_class=gym_class,
            class_date=class_date,
            status=status,
        )

    @staticmethod
    def booked(gym_class, class_date=TODAY):
        return Booking.objects.filter(
            gym_class=gym_class,
            class_date=class_date,
            status=Booking.Status.BOOKED,
        ).count()

    def assert_rejected(self, response, words=None):
        """The booking page came back with an error and nothing was saved."""
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Booking.objects.count(), 0)
        if words:
            self.assertIn(words, response.context["error"])


class BookingRuleTests(BookingTestCase):
    def test_01_active_member_books_a_future_class(self):
        gym_class = self.make_class()

        response = self.book(self.member, gym_class)

        self.assertRedirects(response, reverse("my_bookings"))
        booking = Booking.objects.get()
        self.assertEqual(booking.member, self.member)
        self.assertEqual(booking.gym_class, gym_class)
        self.assertEqual(booking.class_date, TODAY)
        self.assertEqual(booking.status, Booking.Status.BOOKED)

    def test_02_booking_uses_up_one_spot(self):
        gym_class = self.make_class(capacity=3)
        self.assertEqual(3 - self.booked(gym_class), 3)

        self.book(self.member, gym_class)
        self.assertEqual(3 - self.booked(gym_class), 2)

        self.book(self.other, gym_class)
        self.assertEqual(3 - self.booked(gym_class), 1)

    def test_03_full_class_rejects_the_booking(self):
        gym_class = self.make_class(capacity=1)
        self.make_booking(self.other, gym_class)

        self.book(self.member, gym_class)

        self.assertFalse(Booking.objects.filter(member=self.member).exists())
        self.assertEqual(self.booked(gym_class), 1)

    def test_04_cancelled_booking_does_not_use_a_spot(self):
        gym_class = self.make_class(capacity=1)
        self.make_booking(self.other, gym_class, status=Booking.Status.CANCELLED)

        response = self.book(self.member, gym_class)

        self.assertRedirects(response, reverse("my_bookings"))
        self.assertEqual(self.booked(gym_class), 1)

    def test_05_member_without_membership_is_rejected(self):
        nobody = self.make_user("new@nabd.test", User.Role.MEMBER, "Nour")

        response = self.book(nobody, self.make_class())

        self.assert_rejected(response, "active membership")

    def test_06_expired_membership_is_rejected(self):
        expired = self.make_member("old@nabd.test", "Hana", start=-40, end=-10)

        response = self.book(expired, self.make_class())

        self.assert_rejected(response, "active membership")

    def test_07_frozen_membership_is_rejected(self):
        frozen = self.make_member("ice@nabd.test", "Ali", frozen_until=5)

        response = self.book(frozen, self.make_class())

        self.assert_rejected(response, "active membership")

    def test_08_partly_overlapping_class_is_rejected(self):
        first = self.make_class("Yoga", at=time(16, 0), duration=60)
        second = self.make_class("Spin", at=time(16, 30), duration=60)
        self.make_booking(self.member, first)

        response = self.book(self.member, second)

        self.assertEqual(response.status_code, 200)
        self.assertIn("overlaps", response.context["error"])
        self.assertFalse(Booking.objects.filter(gym_class=second).exists())

    def test_09_back_to_back_classes_do_not_overlap(self):
        first = self.make_class("Yoga", at=time(16, 0), duration=60)
        second = self.make_class("Spin", at=time(17, 0), duration=60)

        self.book(self.member, first)
        response = self.book(self.member, second)

        self.assertRedirects(response, reverse("my_bookings"))
        self.assertEqual(self.booked(first), 1)
        self.assertEqual(self.booked(second), 1)

    def test_10_same_time_on_another_date_does_not_overlap(self):
        first = self.make_class("Yoga", at=time(16, 0))
        second = self.make_class("Spin", at=time(16, 0))

        self.book(self.member, first, TODAY)
        response = self.book(self.member, second, NEXT_WEEK)

        self.assertRedirects(response, reverse("my_bookings"))
        self.assertEqual(self.booked(second, NEXT_WEEK), 1)

    def test_11_booking_the_same_class_twice_is_rejected(self):
        gym_class = self.make_class()
        self.book(self.member, gym_class)

        response = self.book(self.member, gym_class)

        self.assertEqual(response.status_code, 200)
        self.assertIn("already booked", response.context["error"])
        self.assertEqual(self.booked(gym_class), 1)

    def test_12_date_in_the_past_is_rejected(self):
        gym_class = self.make_class()

        response = self.book(self.member, gym_class, TODAY - timedelta(days=7))

        self.assert_rejected(response, "past")

    def test_13_date_on_the_wrong_weekday_is_rejected(self):
        gym_class = self.make_class()

        response = self.book(self.member, gym_class, TODAY + timedelta(days=1))

        self.assert_rejected(response, "matches the class day")

    def test_14_class_that_already_started_is_rejected(self):
        gym_class = self.make_class(at=time(9, 0))

        response = self.book(self.member, gym_class, TODAY)

        self.assert_rejected(response, "already started")

    def test_15_capacity_is_counted_for_each_date(self):
        gym_class = self.make_class(capacity=1)
        self.make_booking(self.other, gym_class, TODAY)

        response = self.book(self.member, gym_class, NEXT_WEEK)

        self.assertRedirects(response, reverse("my_bookings"))
        self.assertEqual(self.booked(gym_class, TODAY), 1)
        self.assertEqual(self.booked(gym_class, NEXT_WEEK), 1)


class CancelTests(BookingTestCase):
    def test_01_cancelling_well_before_the_class_works(self):
        gym_class = self.make_class(at=time(16, 0))
        booking = self.make_booking(self.member, gym_class)

        response = self.cancel(self.member, booking)

        self.assertRedirects(response, reverse("my_bookings"))
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.CANCELLED)
        self.assertEqual(booking.cancelled_at, NOW)
        self.assertEqual(self.booked(gym_class), 0)

    def test_02_cancelling_frees_the_spot_for_someone_else(self):
        gym_class = self.make_class(capacity=1, at=time(16, 0))
        booking = self.make_booking(self.member, gym_class)
        self.cancel(self.member, booking)

        response = self.book(self.other, gym_class)

        self.assertRedirects(response, reverse("my_bookings"))
        self.assertEqual(self.booked(gym_class), 1)

    def test_03_cancelling_less_than_two_hours_before_is_rejected(self):
        gym_class = self.make_class(at=time(11, 0))
        booking = self.make_booking(self.member, gym_class)

        response = self.cancel(self.member, booking)

        self.assertEqual(response.status_code, 400)
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.BOOKED)
        self.assertIsNone(booking.cancelled_at)

    def test_04_cancelling_exactly_two_hours_before_is_allowed(self):
        # The code only refuses when now is after the deadline.
        gym_class = self.make_class(at=time(12, 0))
        booking = self.make_booking(self.member, gym_class)

        response = self.cancel(self.member, booking)

        self.assertRedirects(response, reverse("my_bookings"))
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.CANCELLED)

    def test_05_cancelling_one_minute_after_the_deadline_is_rejected(self):
        gym_class = self.make_class(at=time(11, 59))
        booking = self.make_booking(self.member, gym_class)

        response = self.cancel(self.member, booking)

        self.assertEqual(response.status_code, 400)
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.BOOKED)

    def test_06_cancelling_after_the_class_started_is_rejected(self):
        gym_class = self.make_class(at=time(9, 0))
        booking = self.make_booking(self.member, gym_class)

        response = self.cancel(self.member, booking)

        self.assertEqual(response.status_code, 400)
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.BOOKED)

    def test_07_cancelled_booking_can_be_booked_again(self):
        gym_class = self.make_class(at=time(16, 0))
        booking = self.make_booking(self.member, gym_class)
        self.cancel(self.member, booking)

        response = self.book(self.member, gym_class)

        self.assertRedirects(response, reverse("my_bookings"))
        self.assertEqual(Booking.objects.count(), 1)
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.BOOKED)
        self.assertIsNone(booking.cancelled_at)

    def test_08_member_cannot_cancel_someone_elses_booking(self):
        gym_class = self.make_class(at=time(16, 0))
        booking = self.make_booking(self.other, gym_class)

        response = self.cancel(self.member, booking)

        self.assertEqual(response.status_code, 404)
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.BOOKED)

    def test_09_cancelled_booking_cannot_be_cancelled_again(self):
        gym_class = self.make_class(at=time(16, 0))
        booking = self.make_booking(
            self.member, gym_class, status=Booking.Status.CANCELLED
        )

        response = self.cancel(self.member, booking)

        self.assertEqual(response.status_code, 404)

    def test_10_cancel_only_accepts_post(self):
        gym_class = self.make_class(at=time(16, 0))
        booking = self.make_booking(self.member, gym_class)
        self.client.force_login(self.member)

        response = self.client.get(reverse("cancel_booking", args=[booking.pk]))

        self.assertEqual(response.status_code, 405)
        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.BOOKED)


class MyBookingsAndAccessTests(BookingTestCase):
    def test_01_my_bookings_shows_only_my_bookings(self):
        gym_class = self.make_class()
        mine = self.make_booking(self.member, gym_class)
        self.make_booking(self.other, gym_class)
        self.client.force_login(self.member)

        response = self.client.get(reverse("my_bookings"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context["bookings"]), [mine])

    def test_02_trainer_and_admin_get_403(self):
        gym_class = self.make_class()
        booking = self.make_booking(self.member, gym_class)
        pages = [
            ("get", reverse("book_class", args=[gym_class.pk])),
            ("post", reverse("book_class", args=[gym_class.pk])),
            ("get", reverse("my_bookings")),
            ("post", reverse("cancel_booking", args=[booking.pk])),
        ]

        for user in (self.trainer, self.admin):
            self.client.force_login(user)
            for method, url in pages:
                with self.subTest(role=user.role, method=method, url=url):
                    response = getattr(self.client, method)(url)

                    self.assertEqual(response.status_code, 403)

        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.BOOKED)
        self.assertEqual(Booking.objects.count(), 1)

    def test_03_guest_is_sent_to_login(self):
        gym_class = self.make_class()
        booking = self.make_booking(self.member, gym_class)
        pages = [
            ("get", reverse("book_class", args=[gym_class.pk])),
            ("get", reverse("my_bookings")),
            ("post", reverse("cancel_booking", args=[booking.pk])),
        ]

        for method, url in pages:
            with self.subTest(method=method, url=url):
                response = getattr(self.client, method)(url)

                self.assertEqual(response.status_code, 302)
                self.assertIn(reverse("login"), response.url)

        booking.refresh_from_db()
        self.assertEqual(booking.status, Booking.Status.BOOKED)
