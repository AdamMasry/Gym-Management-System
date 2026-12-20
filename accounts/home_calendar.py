import calendar
from datetime import datetime, timedelta

from django.utils import timezone

from memberships.models import CheckIn, Membership
from memberships.streaks import attendance_days, attendance_streak
from training.models import Booking, GymClass

from .models import TodoItem, User


def _valid_day(value, today):
    if not value:
        return None
    try:
        day = datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None
    if abs((day - today).days) > 366:
        return None
    return day


def _valid_month(value, today):
    if not value:
        return None
    try:
        month = datetime.strptime(value, "%Y-%m").date()
    except (TypeError, ValueError):
        return None
    month_start = today.replace(day=1)
    if abs((month - month_start).days) > 366:
        return None
    return month


def calendar_context(user, params, today):
    month_value = _valid_month(params.get("month"), today)
    day_value = _valid_day(params.get("day"), today)

    if day_value:
        month_start = day_value.replace(day=1)
        selected = day_value
    elif month_value:
        month_start = month_value.replace(day=1)
        selected = today if today.year == month_start.year and today.month == month_start.month else month_start
    else:
        month_start = today.replace(day=1)
        selected = today

    weeks = calendar.Calendar(firstweekday=5).monthdatescalendar(
        month_start.year,
        month_start.month,
    )
    visible_start = weeks[0][0]
    visible_end = weeks[-1][-1]

    role_data = {}
    streak = None
    todos = {}

    if user.role == User.Role.MEMBER:
        attended, paused = attendance_days(user, today)
        streak = attendance_streak(attended, paused, today)
        check_in_days = set(
            timezone.localtime(check_in.checked_at).date()
            for check_in in CheckIn.objects.filter(
                member=user,
                checked_at__date__gte=visible_start,
                checked_at__date__lte=visible_end,
            )
        )
        bookings = list(
            Booking.objects.filter(
                member=user,
                status=Booking.Status.BOOKED,
                class_date__gte=visible_start,
                class_date__lte=visible_end,
            ).select_related("gym_class")
            .order_by("class_date", "gym_class__class_time")
        )
        booking_by_day = {}
        for booking in bookings:
            booking_by_day.setdefault(booking.class_date, []).append(booking)

        first_attended = min(attended) if attended else None
        for day in [day for week in weeks for day in week]:
            if day in attended:
                state = "attended"
            elif day >= today:
                state = "next"
            elif day in paused:
                state = "paused"
            elif first_attended is None or day < first_attended:
                state = "none"
            else:
                state = "missed"
            role_data[day] = {
                "state": state,
                "bookings": booking_by_day.get(day, []),
            }

    elif user.role == User.Role.TRAINER:
        class_queryset = list(
            GymClass.objects.filter(trainer=user).order_by("class_time", "name")
        )
        booking_rows = list(
            Booking.objects.filter(
                gym_class__trainer=user,
                status=Booking.Status.BOOKED,
                class_date__gte=visible_start,
                class_date__lte=visible_end,
            ).select_related("gym_class", "member")
            .order_by("class_date", "gym_class__class_time")
        )
        bookings_by_class_day = {}
        for booking in booking_rows:
            key = (booking.class_date, booking.gym_class_id)
            bookings_by_class_day.setdefault(key, []).append(booking)

        todo_rows = TodoItem.objects.filter(
            owner=user,
            date__gte=visible_start,
            date__lte=visible_end,
            is_done=False,
        )
        for todo in todo_rows:
            todos.setdefault(todo.date, []).append(todo)

        for day in [day for week in weeks for day in week]:
            code = GymClass.Day.values[day.weekday()]
            candidates = [
                gym_class for gym_class in class_queryset
                if gym_class.day == code
            ]
            if day < today:
                candidates = [
                    gym_class for gym_class in candidates
                    if bookings_by_class_day.get((day, gym_class.pk))
                ]
            elif day >= today:
                booked_ids = {
                    gym_class_id
                    for class_day, gym_class_id in bookings_by_class_day
                    if class_day == day
                }
                candidates = [
                    gym_class for gym_class in class_queryset
                    if gym_class.day == code or gym_class.pk in booked_ids
                ]

            classes = []
            for gym_class in candidates:
                members = bookings_by_class_day.get((day, gym_class.pk), [])
                if day < today or day >= today or members:
                    percent = min(
                        round(len(members) * 100 / gym_class.capacity),
                        100,
                    )
                    classes.append({
                        "gym_class": gym_class,
                        "booked": len(members),
                        "percent": percent,
                        "members": members,
                    })
            role_data[day] = {
                "classes": sorted(
                    classes,
                    key=lambda item: item["gym_class"].class_time,
                ),
                "todos": todos.get(day, []),
            }

    elif user.role == User.Role.ADMIN:
        check_ins = CheckIn.objects.filter(
            checked_at__gte=timezone.make_aware(
                datetime.combine(visible_start, datetime.min.time())
            ),
            checked_at__lt=timezone.make_aware(
                datetime.combine(visible_end + timedelta(days=1), datetime.min.time())
            ),
        )
        check_in_by_day = {}
        for check_in in check_ins:
            day = timezone.localtime(check_in.checked_at).date()
            check_in_by_day[day] = check_in_by_day.get(day, 0) + 1

        endings = list(
            Membership.objects.filter(
                member__role=User.Role.MEMBER,
                end_date__gte=visible_start,
                end_date__lte=visible_end,
            ).select_related("member", "plan")
        )
        ending_by_day = {}
        for membership in endings:
            ending_by_day.setdefault(membership.end_date, []).append(membership)

        new_members = list(
            User.objects.filter(
                role=User.Role.MEMBER,
                date_joined__gte=timezone.make_aware(
                    datetime.combine(visible_start, datetime.min.time())
                ),
                date_joined__lt=timezone.make_aware(
                    datetime.combine(visible_end + timedelta(days=1), datetime.min.time())
                ),
            )
        )
        new_by_day = {}
        for member in new_members:
            day = timezone.localtime(member.date_joined).date()
            new_by_day.setdefault(day, []).append(member)

        todo_rows = TodoItem.objects.filter(
            owner=user,
            date__gte=visible_start,
            date__lte=visible_end,
            is_done=False,
        )
        for todo in todo_rows:
            todos.setdefault(todo.date, []).append(todo)

        for day in [day for week in weeks for day in week]:
            role_data[day] = {
                "check_ins": check_in_by_day.get(day, 0),
                "ending": ending_by_day.get(day, []),
                "new_members": new_by_day.get(day, []),
                "todos": todos.get(day, []),
            }

    day_dicts = []
    selected_dict = None
    for week in weeks:
        week_dicts = []
        for day in week:
            item = {
                "date": day,
                "in_month": day.month == month_start.month,
                "is_today": day == today,
                "is_selected": day == selected,
                **role_data.get(day, {}),
            }
            week_dicts.append(item)
            if day == selected:
                selected_dict = item
        day_dicts.append(week_dicts)

    if selected_dict is None:
        selected_dict = day_dicts[0][0]

    previous = (month_start - timedelta(days=1)).replace(day=1)
    next_month = (
        month_start + timedelta(days=32)
    ).replace(day=1)

    cal = {
        "cal": {
            "month_start": month_start,
            "previous": previous.strftime("%Y-%m"),
            "next": next_month.strftime("%Y-%m"),
            "today": today,
            "weeks": day_dicts,
            "selected": selected_dict,
            "streak": streak,
        }
    }
    if user.role in (User.Role.TRAINER, User.Role.ADMIN):
        open_items = list(
            TodoItem.objects.filter(owner=user, is_done=False).order_by("date", "id")
        )
        done_items = list(
            TodoItem.objects.filter(owner=user, is_done=True).order_by("-date", "-id")[:5]
        )
        cal["cal"]["todo_open"] = open_items
        cal["cal"]["todo_done"] = done_items
    return cal
