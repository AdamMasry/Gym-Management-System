from datetime import timedelta

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from memberships.models import Membership, MembershipPlan

from .models import Booking, GymClass, WaitlistEntry

PASSWORD = "test-pass-12345"


class WaitlistTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.plan = MembershipPlan.objects.create(name="Monthly", duration_days=60, price="400.00")
        cls.trainer = cls.make_user("coach", User.Role.TRAINER)
        cls.admin = cls.make_user("admin", User.Role.ADMIN)
        cls.booked = cls.make_member("booked")
        cls.a = cls.make_member("a")
        cls.b = cls.make_member("b")
        cls.c = cls.make_member("c")

        cls.start = timezone.localtime() + timedelta(days=7)
        cls.date = cls.start.date()
        cls.gym_class = cls.make_class(cls.start, capacity=1)
        cls.booking = cls.book(cls.booked, cls.gym_class, cls.date)

    @staticmethod
    def make_user(name, role):
        return User.objects.create_user(email=f"{name}@nabd.test", password=PASSWORD, role=role)

    @classmethod
    def make_member(cls, name):
        member = cls.make_user(name, User.Role.MEMBER)
        Membership.subscribe(member, cls.plan)
        return member

    @classmethod
    def make_class(cls, start, capacity, name="Boxing"):
        return GymClass.objects.create(
            trainer=cls.trainer,
            name=name,
            day=GymClass.Day.values[start.weekday()],
            class_time=start.time().replace(microsecond=0),
            duration_minutes=60,
            capacity=capacity,
        )

    @staticmethod
    def book(member, gym_class, class_date):
        return Booking.objects.create(member=member, gym_class=gym_class, class_date=class_date)

    def wait(self, *members, gym_class=None, class_date=None):
        """Add the members to the waitlist in this order."""
        return [
            WaitlistEntry.objects.create(
                member=member,
                gym_class=gym_class or self.gym_class,
                class_date=class_date or self.date,
            )
            for member in members
        ]

    def join(self, member, class_date=None):
        self.client.force_login(member)
        return self.client.post(
            reverse("join_waitlist", args=[self.gym_class.pk]),
            {"class_date": (class_date or self.date).isoformat()},
        )

    def cancel(self, booking):
        self.client.force_login(booking.member)
        return self.client.post(reverse("cancel_booking", args=[booking.pk]))

    def end_membership(self, member):
        yesterday = timezone.localdate() - timedelta(days=1)
        Membership.objects.filter(member=member).update(end_date=yesterday)

    def has_spot(self, member, gym_class=None, class_date=None):
        return Booking.objects.filter(
            member=member,
            gym_class=gym_class or self.gym_class,
            class_date=class_date or self.date,
            status=Booking.Status.BOOKED,
        ).exists()

    def waiting(self):
        return [entry.member for entry in WaitlistEntry.objects.filter(class_date=self.date)]

    # Moving up from the waitlist

    def test_earliest_entry_is_promoted_not_a_later_one(self):
        for member in (self.a, self.b, self.c):
            self.assertRedirects(self.join(member), reverse("my_bookings"))
        self.assertRedirects(self.cancel(self.booking), reverse("my_bookings"))
        self.assertTrue(self.has_spot(self.a))
        self.assertFalse(self.has_spot(self.b))
        self.assertFalse(self.has_spot(self.c))
        self.assertEqual(self.waiting(), [self.b, self.c])

    def test_second_cancel_promotes_the_next_member(self):
        self.wait(self.a, self.b, self.c)
        self.cancel(self.booking)
        self.cancel(Booking.objects.get(member=self.a))
        self.assertTrue(self.has_spot(self.b))
        self.assertFalse(self.has_spot(self.a))
        self.assertFalse(self.has_spot(self.c))
        self.assertEqual(self.waiting(), [self.c])

    def test_join_time_decides_before_the_id(self):
        first, second = self.wait(self.a, self.b)
        later = timezone.now() + timedelta(minutes=5)
        WaitlistEntry.objects.filter(pk=first.pk).update(joined_at=later)
        self.cancel(self.booking)
        self.assertTrue(self.has_spot(self.b))
        self.assertEqual(self.waiting(), [self.a])

    def test_id_decides_when_the_join_time_is_equal(self):
        self.wait(self.b, self.a)
        WaitlistEntry.objects.update(joined_at=timezone.now())
        self.assertEqual([entry.place for entry in WaitlistEntry.objects.all()], [1, 2])
        self.cancel(self.booking)
        self.assertTrue(self.has_spot(self.b))
        self.assertEqual(self.waiting(), [self.a])

    def test_each_date_has_its_own_waitlist(self):
        next_date = self.date + timedelta(days=7)
        self.book(self.c, self.gym_class, next_date)
        self.wait(self.a, class_date=next_date)
        self.cancel(self.booking)
        self.assertFalse(self.has_spot(self.a))
        self.assertFalse(self.has_spot(self.a, class_date=next_date))
        self.assertEqual(WaitlistEntry.objects.get().member, self.a)

    def test_member_without_active_membership_is_skipped(self):
        self.wait(self.a, self.b, self.c)
        self.end_membership(self.a)
        self.cancel(self.booking)
        self.assertFalse(self.has_spot(self.a))
        self.assertTrue(self.has_spot(self.b))
        self.assertEqual(self.waiting(), [self.c])

    def test_member_with_an_overlapping_booking_is_skipped(self):
        self.wait(self.a, self.b)
        self.book(self.a, self.make_class(self.start, capacity=5, name="Yoga"), self.date)
        self.cancel(self.booking)
        self.assertFalse(self.has_spot(self.a))
        self.assertTrue(self.has_spot(self.b))
        self.assertEqual(self.waiting(), [])

    def test_promotion_reuses_a_cancelled_booking(self):
        old = self.book(self.a, self.gym_class, self.date)
        old.status = Booking.Status.CANCELLED
        old.cancelled_at = timezone.now()
        old.save()
        self.wait(self.a)
        self.cancel(self.booking)
        old.refresh_from_db()
        self.assertEqual(old.status, Booking.Status.BOOKED)
        self.assertIsNone(old.cancelled_at)
        self.assertTrue(old.from_waitlist)

    def test_cancel_with_an_empty_waitlist(self):
        self.assertRedirects(self.cancel(self.booking), reverse("my_bookings"))
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.status, Booking.Status.CANCELLED)
        self.assertEqual(Booking.objects.count(), 1)

    def test_late_cancel_is_refused_and_promotes_nobody(self):
        start = timezone.localtime() + timedelta(hours=1)
        soon = self.make_class(start, capacity=1, name="Spin")
        booking = self.book(self.booked, soon, start.date())
        self.wait(self.a, gym_class=soon, class_date=start.date())
        response = self.cancel(booking)
        self.assertContains(response, "Cancellation is not allowed", status_code=400)
        self.assertTrue(self.has_spot(self.booked, soon, start.date()))
        self.assertFalse(self.has_spot(self.a, soon, start.date()))
        self.assertEqual(WaitlistEntry.objects.count(), 1)

    def test_no_promotion_while_the_class_is_over_capacity(self):
        self.book(self.c, self.gym_class, self.date)
        self.wait(self.a)
        self.cancel(self.booking)
        self.assertFalse(self.has_spot(self.a))
        self.assertEqual(self.waiting(), [self.a])

    def test_bigger_capacity_promotes_in_order(self):
        self.wait(self.a, self.b, self.c)
        self.client.force_login(self.trainer)
        response = self.client.post(reverse("class_edit", args=[self.gym_class.pk]), {
            "name": self.gym_class.name,
            "day": self.gym_class.day,
            "class_time": self.gym_class.class_time.isoformat(),
            "duration_minutes": 60,
            "capacity": 3,
        })
        self.assertRedirects(response, reverse("class_schedule"))
        self.assertTrue(self.has_spot(self.a))
        self.assertTrue(self.has_spot(self.b))
        self.assertFalse(self.has_spot(self.c))
        self.assertEqual(self.waiting(), [self.c])

    # Joining

    def test_cannot_join_when_the_class_has_open_spots(self):
        self.cancel(self.booking)
        response = self.join(self.a)
        self.assertContains(response, "This class has open spots. You can book it now.", status_code=400)
        self.assertFalse(WaitlistEntry.objects.exists())

    def test_cannot_join_twice(self):
        self.join(self.a)
        response = self.join(self.a)
        self.assertContains(response, "You are already on this waitlist.", status_code=400)
        self.assertEqual(WaitlistEntry.objects.count(), 1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.wait(self.a)

    def test_cannot_join_when_already_booked(self):
        response = self.join(self.booked)
        self.assertContains(response, "You have already booked this class.", status_code=400)
        self.assertFalse(WaitlistEntry.objects.exists())

    def test_cannot_join_without_an_active_membership(self):
        guest = self.make_user("guest", User.Role.MEMBER)
        self.end_membership(self.a)
        Membership.objects.get(member=self.b).freeze(10)
        for member in (guest, self.a, self.b):
            with self.subTest(member=member.email):
                response = self.join(member)
                self.assertContains(response, "You need an active membership", status_code=400)
        self.assertFalse(WaitlistEntry.objects.exists())

    def test_cannot_join_for_a_wrong_or_past_date(self):
        for days in (1, -14):
            with self.subTest(days=days):
                response = self.join(self.a, self.date + timedelta(days=days))
                self.assertEqual(response.status_code, 400)
        self.assertFalse(WaitlistEntry.objects.exists())

    def test_cannot_join_when_it_overlaps_a_booking(self):
        self.book(self.a, self.make_class(self.start, capacity=5, name="Yoga"), self.date)
        response = self.join(self.a)
        self.assertContains(response, "This class overlaps another booking.", status_code=400)
        self.assertFalse(WaitlistEntry.objects.exists())

    # Leaving and access

    def test_leave_removes_only_your_own_entry(self):
        mine, theirs = self.wait(self.a, self.b)
        self.client.force_login(self.a)
        self.assertEqual(self.client.post(reverse("leave_waitlist", args=[theirs.pk])).status_code, 404)
        self.assertEqual(self.waiting(), [self.a, self.b])
        response = self.client.post(reverse("leave_waitlist", args=[mine.pk]))
        self.assertRedirects(response, reverse("my_bookings"))
        self.assertEqual(self.waiting(), [self.b])

    def test_only_members_can_use_the_waitlist(self):
        entry = self.wait(self.a)[0]
        urls = [
            reverse("join_waitlist", args=[self.gym_class.pk]),
            reverse("leave_waitlist", args=[entry.pk]),
        ]
        for url in urls:
            for user in (self.trainer, self.admin):
                with self.subTest(url=url, user=user.email):
                    self.client.force_login(user)
                    self.assertEqual(self.client.post(url).status_code, 403)
            self.client.logout()
            self.assertRedirects(self.client.post(url), f"{reverse('login')}?next={url}")
        self.assertEqual(WaitlistEntry.objects.count(), 1)

    # Pages

    def test_pages_show_the_real_place_in_line(self):
        entry = self.wait(self.a, self.b, self.c)[0]
        book_page = reverse("book_class", args=[self.gym_class.pk])
        for number, member in enumerate((self.a, self.b, self.c), start=1):
            self.client.force_login(member)
            self.assertContains(self.client.get(reverse("my_bookings")), f"Number {number} in line")
            response = self.client.post(book_page, {"class_date": self.date.isoformat()})
            self.assertContains(response, f"You are number {number} in line.")
        self.client.force_login(self.a)
        self.client.post(reverse("leave_waitlist", args=[entry.pk]))
        self.client.force_login(self.b)
        self.assertContains(self.client.get(reverse("my_bookings")), "Number 1 in line")

    def test_join_button_only_shows_when_the_date_is_full(self):
        self.client.force_login(self.a)
        page = reverse("book_class", args=[self.gym_class.pk])
        full = self.client.post(page, {"class_date": self.date.isoformat()})
        self.assertContains(full, "Join Waitlist")
        self.assertContains(full, "You would be number 1 in line.")
        Booking.objects.all().delete()
        self.assertNotContains(self.client.get(page), "Join Waitlist")

    def test_promoted_member_sees_where_the_spot_came_from(self):
        self.wait(self.a)
        self.cancel(self.booking)
        self.client.force_login(self.a)
        for page in ("my_bookings", "home"):
            with self.subTest(page=page):
                self.assertContains(self.client.get(reverse(page)), "You got this spot from the waitlist")
