from datetime import date

from django.test import SimpleTestCase

from .streaks import attendance_streak


class AttendanceStreakTests(SimpleTestCase):
    def test_attendance_streak_table(self):
        rows = [
            ("no check-ins", set(), set(), 9, 0),
            ("one miss", {5, 6, 7, 9}, set(), 9, 4),
            ("two misses in a row", {5, 6, 9}, set(), 9, 1),
            ("broken, not back yet", {5, 6}, set(), 9, 0),
            ("today is not a miss", {5, 6}, set(), 8, 2),
            ("two misses in a week", {5, 7, 9, 10, 11}, set(), 11, 5),
            ("third miss in a week", {5, 7, 9, 11}, set(), 11, 1),
            (
                "new week starts again",
                {5, 7, 9, 10, 11, 12, 14, 16},
                set(),
                16,
                8,
            ),
            ("Friday and Saturday", {9, 10, 13}, set(), 13, 1),
            ("frozen days", {5, 6, 11}, {7, 8, 9, 10}, 11, 3),
            ("pause between misses", {5, 9}, {7}, 9, 2),
            ("pause, then third miss", {5, 9, 11}, {7}, 11, 1),
            ("expired until today", {5, 6}, set(range(7, 12)), 11, 2),
            ("attended wins over pause", {5, 6}, {6}, 6, 2),
        ]

        for name, attended, paused, today_day, expected in rows:
            with self.subTest(name=name):
                attended_dates = {
                    date(2026, 12, day) for day in attended
                }
                paused_dates = {
                    date(2026, 12, day) for day in paused
                }
                result = attendance_streak(
                    attended_dates,
                    paused_dates,
                    date(2026, 12, today_day),
                )
                self.assertEqual(result, expected)
