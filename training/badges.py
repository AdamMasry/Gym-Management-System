from django.utils import timezone

from memberships.streaks import attendance_days, attendance_streak

from .models import Badge

# (code, name, what it takes, kind, target). The streak uses the same rule as the home calendar (#47).
BADGES = [
    ("visits-1", "First Visit", "Check in at the gym once", "visits", 1),
    ("streak-3", "On a Roll", "Keep a 3 day streak", "streak", 3),
    ("streak-7", "One Week Strong", "Keep a 7 day streak", "streak", 7),
    ("visits-10", "Regular", "Visit the gym 10 times", "visits", 10),
    ("streak-14", "Two Weeks Strong", "Keep a 14 day streak", "streak", 14),
    ("visits-25", "Committed", "Visit the gym 25 times", "visits", 25),
    ("streak-30", "Unstoppable", "Keep a 30 day streak", "streak", 30),
    ("visits-50", "Half Century", "Visit the gym 50 times", "visits", 50),
    ("visits-100", "Century", "Visit the gym 100 times", "visits", 100),
]


def member_progress(member, today=None):
    today = today or timezone.localdate()
    attended, paused = attendance_days(member, today)
    return {
        "streak": attendance_streak(attended, paused, today),
        "visits": len({day for day in attended if day <= today}),
    }


def award_badges(member, today=None):
    progress = member_progress(member, today)
    owned = set(member.badges.values_list("code", flat=True))
    new = []
    for code, name, rule, kind, target in BADGES:
        if code not in owned and progress[kind] >= target:
            badge, created = Badge.objects.get_or_create(member=member, code=code)
            if created:
                new.append(badge)
    return new


def badge_board(member, today=None):
    progress = member_progress(member, today)
    earned = {badge.code: badge.earned_at for badge in member.badges.all()}
    board = []
    for code, name, rule, kind, target in BADGES:
        board.append({
            "name": name,
            "rule": rule,
            "earned_at": earned.get(code),
            "progress": min(progress[kind], target),
            "target": target,
        })
    return {"badges": board, "earned_count": len(earned), **progress}
