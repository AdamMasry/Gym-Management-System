from datetime import datetime, timedelta
from django.db.models import Count, Q, Sum
from django.views.decorators.http import require_POST
from django.utils import timezone
from memberships.checkin import check_in_by_text
from memberships.desk import EXPIRING_DAYS, desk_context
from memberships.models import Membership, MembershipPlan, Payment, PromoCode
from training.badges import award_badges, badge_board
from training.models import Booking, GymClass, PlanExercise, TrainerAssignment, WorkoutPlan
from django.shortcuts import render, redirect
from django.urls import reverse
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404
from .forms import AdminUserForm, ProfileForm, TodoForm
from .forms import AdminUserForm, ProfileForm, UserCreateForm
# Create your views here.
from .forms import SignUpForm
from .models import TodoItem, User
from .permissions import admin_required, role_required
from .home_calendar import calendar_context


def signup(request):
    if request.method == "POST":
        form = SignUpForm(request.POST)
        if form.is_valid():
            user = form.save()  # role defaults to Member
            login(request, user)
            return redirect("home")
    else:
        form = SignUpForm()
    return render(request, "accounts/signup.html", {"form": form})


DAY_CODES = GymClass.Day.values  # ["MON", "TUE", ..., "SUN"]


def next_date_of(gym_class, now):
    """The next date this weekly class happens (today only if it has not started)."""
    days_ahead = (DAY_CODES.index(gym_class.day) - now.weekday()) % 7
    if days_ahead == 0 and gym_class.class_time <= now.time():
        days_ahead = 7
    return now.date() + timedelta(days=days_ahead)


def booked_on(gym_class, class_date):
    return Booking.objects.filter(
        gym_class=gym_class,
        class_date=class_date,
        status=Booking.Status.BOOKED,
    ).count()


def classes_with_bookings(queryset, class_date):
    """Adds .booked, .spots_left and .percent to each class for one date."""
    queryset = queryset.annotate(
        booked=Count(
            "bookings",
            filter=Q(
                bookings__class_date=class_date,
                bookings__status=Booking.Status.BOOKED,
            ),
        )
    ).order_by("class_time")
    classes = list(queryset)
    for gym_class in classes:
        gym_class.spots_left = max(gym_class.capacity - gym_class.booked, 0)
        gym_class.percent = round(gym_class.booked * 100 / gym_class.capacity)
    return classes


def visitor_context():
    day_order = {code: index for index, code in enumerate(DAY_CODES)}
    classes = sorted(
        GymClass.objects.all(),
        key=lambda c: (day_order[c.day], c.class_time),
    )
    return {
        "plans": MembershipPlan.objects.filter(is_active=True)[:3],
        "preview_classes": classes[:6],
    }


def member_context(user, now):
    today = now.date()
    today_code = DAY_CODES[today.weekday()]
    context = {}

    membership = (
        Membership.objects.filter(member=user).select_related("plan").first()
    )
    context["membership"] = membership
    if membership:
        total_days = max((membership.end_date - membership.start_date).days, 1)
        used_days = min(max((today - membership.start_date).days, 0), total_days)
        context["days_left"] = max((membership.end_date - today).days, 0)
        context["used_days"] = used_days
        context["total_days"] = total_days
        context["used_percent"] = round(used_days * 100 / total_days)

    now_naive = now.replace(tzinfo=None)
    bookings = (
        Booking.objects.filter(
            member=user,
            status=Booking.Status.BOOKED,
            class_date__gte=today,
        )
        .select_related("gym_class", "gym_class__trainer")
        .order_by("class_date", "gym_class__class_time")
    )
    for booking in bookings:
        start = datetime.combine(booking.class_date, booking.gym_class.class_time)
        if start > now_naive:
            days_until = (booking.class_date - today).days
            context["next_class"] = {
                "booking": booking,
                "when": (
                    "Today" if days_until == 0
                    else "Tomorrow" if days_until == 1
                    else f"In {days_until} days"
                ),
                "spots_left": max(
                    booking.gym_class.capacity
                    - booked_on(booking.gym_class, booking.class_date),
                    0,
                ),
            }
            break

    booked_ids = set(
        Booking.objects.filter(
            member=user, class_date=today, status=Booking.Status.BOOKED
        ).values_list("gym_class_id", flat=True)
    )
    todays = classes_with_bookings(
        GymClass.objects.filter(day=today_code, class_time__gt=now.time()),
        today,
    )
    today_classes = []
    for gym_class in todays:
        gym_class.is_booked = gym_class.pk in booked_ids
        if gym_class.spots_left > 0 or gym_class.is_booked:
            today_classes.append(gym_class)
    context["today_classes"] = today_classes

    assignment = (
        TrainerAssignment.objects.filter(member=user)
        .select_related("trainer")
        .first()
    )
    context["coach"] = assignment.trainer if assignment else None
    context["has_plan"] = WorkoutPlan.objects.filter(member=user).exists()
    context["today_exercises"] = PlanExercise.objects.filter(
        plan__member=user, day=today_code
    )[:4]
    return context


def trainer_context(user, now):
    today = now.date()
    today_code = DAY_CODES[today.weekday()]
    context = {}

    my_classes = list(GymClass.objects.filter(trainer=user))
    context["class_count"] = len(my_classes)
    if my_classes:
        gym_class = min(
            my_classes, key=lambda c: (next_date_of(c, now), c.class_time)
        )
        class_date = next_date_of(gym_class, now)
        booked = booked_on(gym_class, class_date)
        context["next_class"] = {
            "gym_class": gym_class,
            "date": class_date,
            "booked": booked,
            "spots_left": max(gym_class.capacity - booked, 0),
            "percent": round(booked * 100 / gym_class.capacity),
        }

    with_plan = set(
        WorkoutPlan.objects.filter(trainer=user).values_list("member_id", flat=True)
    )
    assignments = TrainerAssignment.objects.filter(trainer=user).select_related(
        "member"
    )
    members = [
        {"user": a.member, "has_plan": a.member_id in with_plan}
        for a in assignments
    ]
    context["member_count"] = len(members)
    context["members"] = members[:4]
    context["no_plan"] = [m for m in members if not m["has_plan"]][:3]
    context["no_plan_count"] = len([m for m in members if not m["has_plan"]])
    context["plan_count"] = WorkoutPlan.objects.filter(trainer=user).count()
    context["today_classes"] = classes_with_bookings(
        GymClass.objects.filter(trainer=user, day=today_code), today
    )
    return context


def month_bounds(today):
    """Midnight on the 1st of this month and of next month, in Cairo time."""
    start = timezone.make_aware(datetime(today.year, today.month, 1))
    if today.month == 12:
        end = timezone.make_aware(datetime(today.year + 1, 1, 1))
    else:
        end = timezone.make_aware(datetime(today.year, today.month + 1, 1))
    return start, end


EXPIRING_ROWS = 10


def admin_context(today):
    month_start, next_month_start = month_bounds(today)
    payments = Payment.objects.filter(
        payment_date__gte=month_start,
        payment_date__lt=next_month_start,
        status=Payment.Status.PAID,
    ).aggregate(total=Sum("amount"), count=Count("id"))

    memberships = Membership.objects.filter(member__role=User.Role.MEMBER)
    current = memberships.filter(end_date__gte=today)

    expiring_until = today + timedelta(days=EXPIRING_DAYS)
    expiring = (
        memberships.filter(end_date__gte=today, end_date__lte=expiring_until)
        .select_related("member", "plan")
        .order_by(
            "end_date",
            "member__first_name",
            "member__last_name",
            "member__email",
        )
    )
    expiring_rows = list(expiring[:EXPIRING_ROWS])
    for membership in expiring_rows:
        membership.days_left = (membership.end_date - today).days

    return {
        "stats": {
            "members": User.objects.filter(role=User.Role.MEMBER).count(),
            "active": current.filter(
                Q(frozen_until__isnull=True) | Q(frozen_until__lte=today)
            ).count(),
            "frozen": current.filter(frozen_until__gt=today).count(),
            "ending": expiring.count(),
            "revenue": payments["total"] or 0,
            "payments": payments["count"],
            "promos": PromoCode.objects.filter(
                is_active=True, expiry_date__gte=today
            ).count(),
            "waiting": Payment.objects.filter(
                status=Payment.Status.PENDING,
            ).filter(
                Q(review_note__gt="")
                | Q(screenshot__isnull=False)
            ).count(),
        },
        "month_start": today.replace(day=1),
        "expiring": expiring_rows,
        "expiring_until": expiring_until,
    }


def home(request):
    now = timezone.localtime()
    user = request.user

    if not user.is_authenticated:
        context = visitor_context()
    elif user.role == User.Role.MEMBER:
        context = member_context(user, now)
        context.update(calendar_context(user, request.GET, now.date()))
    elif user.role == User.Role.TRAINER:
        context = trainer_context(user, now)
        context.update(calendar_context(user, request.GET, now.date()))
    elif user.role == User.Role.RECEPTIONIST:
        result = None
        if request.method == "POST":
            result = check_in_by_text(request.POST.get("code", ""), user)
        context = {"result": result, **desk_context()}
    else:
        context = admin_context(now.date())
        context.update(calendar_context(user, request.GET, now.date()))

    return render(request, "accounts/home.html", context)


@require_POST
@role_required(User.Role.ADMIN, User.Role.TRAINER)
def todo_add(request):
    form = TodoForm(request.POST)
    if form.is_valid():
        item = form.save(commit=False)
        item.owner = request.user
        item.save()
        return redirect(f"{reverse('home')}?day={item.date.isoformat()}#calendar")
    return render(request, "accounts/todo_form.html", {"form": form})


@role_required(User.Role.ADMIN, User.Role.TRAINER)
def todo_edit(request, pk):
    item = get_object_or_404(TodoItem, pk=pk, owner=request.user)
    if request.method == "POST":
        form = TodoForm(request.POST, instance=item)
        if form.is_valid():
            item = form.save()
            return redirect(f"{reverse('home')}?day={item.date.isoformat()}#calendar")
    else:
        form = TodoForm(instance=item)
    return render(request, "accounts/todo_form.html", {"form": form, "item": item})


@require_POST
@role_required(User.Role.ADMIN, User.Role.TRAINER)
def todo_tick(request, pk):
    item = get_object_or_404(TodoItem, pk=pk, owner=request.user)
    item.is_done = not item.is_done
    item.save(update_fields=["is_done"])
    return redirect(f"{reverse('home')}?day={item.date.isoformat()}#calendar")


@require_POST
@role_required(User.Role.ADMIN, User.Role.TRAINER)
def todo_delete(request, pk):
    item = get_object_or_404(TodoItem, pk=pk, owner=request.user)
    item.delete()
    return redirect(f"{reverse('home')}?day={timezone.localdate().isoformat()}#calendar")


@admin_required
def admin_panel(request):
    return render(request, "accounts/admin_panel.html")

@login_required
def profile_edit(request):
    if request.method == "POST":
        form = ProfileForm(request.POST, request.FILES, instance=request.user)
        if form.is_valid():
            form.save()
            return redirect("home")
    else:
        form = ProfileForm(instance=request.user)
    context = {"form": form}
    if request.user.role == User.Role.MEMBER:
        award_badges(request.user)
        context["board"] = badge_board(request.user)
    return render(request, "accounts/profile_edit.html", context)


@admin_required
def user_list(request):
    users = User.objects.order_by("email")
    role = request.GET.get("role", "")
    if role in User.Role.values:
        users = users.filter(role=role)
    return render(request, "accounts/user_list.html", {
        "users": users,
        "roles": User.Role.choices,
        "selected_role": role,
    })


@admin_required
def user_edit(request, pk):
    target = get_object_or_404(User, pk=pk)
    if request.method == "POST":
        form = AdminUserForm(request.POST, instance=target, acting_user=request.user)
        if form.is_valid():
            form.save()
            return redirect("user_list")
    else:
        form = AdminUserForm(instance=target, acting_user=request.user)
    return render(request, "accounts/user_edit.html", {"form": form, "target": target})

@admin_required
def user_create(request):
    if request.method == "POST":
        form = UserCreateForm(request.POST)
        if form.is_valid():
            form.save()
            return redirect("user_list")
    else:
        form = UserCreateForm()
    return render(request, "accounts/user_create.html", {"form": form})