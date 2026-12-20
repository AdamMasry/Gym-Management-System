from datetime import date, timedelta

from django.utils import timezone

from .models import CheckIn, Membership


def attendance_streak(
    attended_days: set[date],
    paused_days: set[date],
    today: date,
) -> int:
    attended_days = {day for day in attended_days if day <= today}
    if not attended_days:
        return 0

    count = 0
    misses_in_row = 0
    misses_this_week = 0
    day = min(attended_days)

    while day <= today:
        if day.weekday() == 5:
            misses_this_week = 0

        if day in attended_days:
            count += 1
            misses_in_row = 0
        elif day == today or day in paused_days:
            misses_in_row = 0
        else:
            if count > 0:
                misses_in_row += 1
                misses_this_week += 1
                if misses_in_row == 2 or misses_this_week == 3:
                    count = 0
                    misses_in_row = 0
                    misses_this_week = 0

        day += timedelta(days=1)

    return count


def attendance_days(member, today) -> tuple[set[date], set[date]]:
    attended = set(
        timezone.localtime(check_in.checked_at).date()
        for check_in in CheckIn.objects.filter(member=member)
    )

    membership = Membership.objects.filter(member=member).first()
    paused = set()

    if membership is None:
        if attended:
            day = min(attended)
            while day <= today:
                paused.add(day)
                day += timedelta(days=1)
        return attended, paused

    for pause in membership.pauses.filter(
        start_date__lte=today,
    ):
        day = pause.start_date
        end = min(pause.end_date, today)
        while day <= end:
            paused.add(day)
            day += timedelta(days=1)

    day = membership.end_date + timedelta(days=1)
    while day <= today:
        paused.add(day)
        day += timedelta(days=1)

    return attended, paused
