from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from datetime import datetime, timedelta

from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.db.models.functions import Length
from django.http import JsonResponse
from django.urls import reverse
from django.utils import timezone

from memberships.models import CheckIn, Membership

from accounts.models import User
from accounts.permissions import role_required

from .forms import (
    AssignTrainerForm,
    BookingForm,
    ExerciseForm,
    ExerciseFormSet,
    GymClassForm,
    LiftLogForm,
    MessageForm,
    TrainerProfileForm,
    WeightLogForm,
    WorkoutPlanForm,
)
from .models import (
    Booking,
    Exercise,
    GymClass,
    LiftLog,
    Message,
    TrainerAssignment,
    TrainerProfile,
    WaitlistEntry,
    WeightLog,
    WorkoutPlan,
)


@login_required
def trainer_list(request):
    profiles = TrainerProfile.objects.filter(
        user__is_active=True,
        user__role=User.Role.TRAINER,
    ).select_related("user")
    return render(request, "training/trainer_list.html", {"profiles": profiles})


@login_required
def trainer_detail(request, pk):
    profile = get_object_or_404(
        TrainerProfile,
        pk=pk,
        user__is_active=True,
        user__role=User.Role.TRAINER,
    )
    return render(request, "training/trainer_detail.html", {"profile": profile})


@role_required(User.Role.TRAINER)
def edit_my_profile(request):
    profile = TrainerProfile.objects.filter(user=request.user).first()
    if request.method == "POST":
        form = TrainerProfileForm(request.POST, instance=profile)
        if form.is_valid():
            profile = form.save(commit=False)
            profile.user = request.user
            profile.save()
            return redirect("trainer_detail", pk=profile.pk)
    else:
        form = TrainerProfileForm(instance=profile)
    return render(request, "training/edit_profile.html", {"form": form, "is_new": profile is None})


@role_required(User.Role.TRAINER)
def my_members(request):
    assignments = list(
        request.user.assigned_members.filter(member__is_active=True)
        .select_related("member")
        .order_by("member__first_name")
    )
    unread = dict(
        Message.objects.filter(trainer=request.user, read_at__isnull=True)
        .exclude(sender=request.user)
        .values_list("member")
        .annotate(count=Count("id"))
    )
    for assignment in assignments:
        assignment.unread = unread.get(assignment.member_id, 0)
    return render(request, "training/my_members.html", {"assignments": assignments})


@role_required(User.Role.ADMIN)
def assign_trainer(request):
    if request.method == "POST":
        form = AssignTrainerForm(request.POST)
        if form.is_valid():
            TrainerAssignment.objects.update_or_create(
                member=form.cleaned_data["member"],
                defaults={"trainer": form.cleaned_data["trainer"]},
            )
            return redirect("assign_trainer")
    else:
        form = AssignTrainerForm()
    assignments = TrainerAssignment.objects.select_related("member", "trainer").order_by(
        "trainer__first_name", "member__first_name"
    )
    return render(request, "training/assign_trainer.html", {"form": form, "assignments": assignments})


@require_POST
@role_required(User.Role.ADMIN)
def unassign_trainer(request, pk):
    get_object_or_404(TrainerAssignment, pk=pk).delete()
    return redirect("assign_trainer")

@login_required
def class_schedule(request):
    classes = GymClass.objects.select_related("trainer").all()

    day_groups = []

    for day_value, day_label in GymClass.Day.choices:
        day_classes = classes.filter(
            day=day_value
        ).order_by("class_time", "name")

        day_groups.append({
            "day": day_label,
            "classes": day_classes,
        })

    return render(
        request,
        "training/class_schedule.html",
        {"day_groups": day_groups},
    )


@role_required(User.Role.TRAINER)
def class_create(request):
    if request.method == "POST":
        form = GymClassForm(request.POST)

        if form.is_valid():
            gym_class = form.save(commit=False)
            gym_class.trainer = request.user
            gym_class.save()

            return redirect("class_schedule")

    else:
        form = GymClassForm()

    return render(
        request,
        "training/class_form.html",
        {
            "form": form,
            "is_new": True,
        },
    )


@role_required(User.Role.TRAINER)
def class_edit(request, pk):
    gym_class = get_object_or_404(
        GymClass,
        pk=pk,
        trainer=request.user,
    )

    if request.method == "POST":
        form = GymClassForm(
            request.POST,
            instance=gym_class,
        )

        if form.is_valid():
            with transaction.atomic():
                GymClass.objects.select_for_update().get(pk=pk)
                gym_class = form.save()

                # A bigger class can have room for members who are waiting.
                dates = WaitlistEntry.objects.filter(
                    gym_class=gym_class, class_date__gte=timezone.localdate()
                ).values_list("class_date", flat=True)
                for class_date in sorted(set(dates)):
                    fill_from_waitlist(gym_class, class_date)

            return redirect("class_schedule")

    else:
        form = GymClassForm(instance=gym_class)

    return render(
        request,
        "training/class_form.html",
        {
            "form": form,
            "is_new": False,
        },
    )


def exercises_by_day(plan):
    exercises = list(plan.exercises.all())
    days = []
    for day_value, day_label in GymClass.Day.choices:
        day_exercises = [exercise for exercise in exercises if exercise.day == day_value]
        if day_exercises:
            days.append({"day": day_label, "exercises": day_exercises})
    return days


def get_my_member(request, member_id):
    # Trainers can only reach members an admin assigned to them.
    return get_object_or_404(
        User,
        pk=member_id,
        role=User.Role.MEMBER,
        trainer_assignment__trainer=request.user,
    )


def get_my_plan(request, pk):
    return get_object_or_404(
        WorkoutPlan.objects.select_related("member"),
        pk=pk,
        member__trainer_assignment__trainer=request.user,
    )


@role_required(User.Role.MEMBER)
def my_workout_plan(request):
    plan = request.user.workout_plans.select_related("trainer").first()
    days = exercises_by_day(plan) if plan else []
    return render(request, "training/my_workout_plan.html", {"plan": plan, "days": days})


@role_required(User.Role.TRAINER)
def member_workout_plans(request, member_id):
    member = get_my_member(request, member_id)
    plans = list(member.workout_plans.all())
    current = plans[0] if plans else None
    return render(
        request,
        "training/member_workout_plans.html",
        {
            "member": member,
            "current": current,
            "days": exercises_by_day(current) if current else [],
            "older_plans": plans[1:],
        },
    )


def save_plan_form(request, plan, member):
    form = WorkoutPlanForm(request.POST or None, instance=plan)
    formset = ExerciseFormSet(request.POST or None, instance=plan)
    if request.method == "POST" and form.is_valid() and formset.is_valid():
        plan = form.save(commit=False)
        plan.member = member
        plan.trainer = request.user
        plan.save()
        formset.instance = plan
        formset.save()
        return None
    return render(
        request,
        "training/workout_plan_form.html",
        {"form": form, "formset": formset, "member": member, "is_new": plan.pk is None},
    )


@role_required(User.Role.TRAINER)
def workout_plan_create(request, member_id):
    member = get_my_member(request, member_id)
    response = save_plan_form(request, WorkoutPlan(member=member), member)
    return response or redirect("member_workout_plans", member_id=member.pk)


@role_required(User.Role.TRAINER)
def workout_plan_edit(request, pk):
    plan = get_my_plan(request, pk)
    response = save_plan_form(request, plan, plan.member)
    return response or redirect("member_workout_plans", member_id=plan.member_id)


@require_POST
@role_required(User.Role.TRAINER)
def workout_plan_delete(request, pk):
    plan = get_my_plan(request, pk)
    plan.delete()
    return redirect("member_workout_plans", member_id=plan.member_id)

def starts_at(gym_class, class_date):
    return timezone.make_aware(datetime.combine(class_date, gym_class.class_time))


def spots_left(gym_class, class_date):
    booked = Booking.objects.filter(
        gym_class=gym_class,
        class_date=class_date,
        status=Booking.Status.BOOKED,
    ).count()
    return max(0, gym_class.capacity - booked)


def check_can_book(member, gym_class, class_date):
    """Raise ValidationError if the member cannot take a spot on this date.

    Booking, joining the waitlist and moving up from it all use these checks.
    """
    if class_date < timezone.localdate():
        raise ValidationError("You cannot book a class in the past.")

    if GymClass.Day.values[class_date.weekday()] != gym_class.day:
        raise ValidationError("Please select a date that matches the class day.")

    start = starts_at(gym_class, class_date)
    if start <= timezone.now():
        raise ValidationError("This class has already started.")

    membership = Membership.objects.filter(member=member).first()
    if membership is None or membership.status != Membership.Status.ACTIVE:
        raise ValidationError("You need an active membership to book a class.")

    end = start + timedelta(minutes=gym_class.duration_minutes)
    bookings = Booking.objects.filter(
        member=member,
        class_date=class_date,
        status=Booking.Status.BOOKED,
    ).select_related("gym_class")

    if any(booking.gym_class_id == gym_class.pk for booking in bookings):
        raise ValidationError("You have already booked this class.")

    for booking in bookings:
        other_start = starts_at(booking.gym_class, class_date)
        other_end = other_start + timedelta(minutes=booking.gym_class.duration_minutes)
        if start < other_end and other_start < end:
            raise ValidationError("This class overlaps another booking.")


def save_booking(member, gym_class, class_date, from_waitlist=False):
    """Create the booking, or reuse the one this member cancelled before."""
    booking, _ = Booking.objects.update_or_create(
        member=member,
        gym_class=gym_class,
        class_date=class_date,
        defaults={
            "status": Booking.Status.BOOKED,
            "cancelled_at": None,
            "from_waitlist": from_waitlist,
        },
    )
    transaction.on_commit(lambda: email_booking(booking.pk))
    return booking


def email_booking(booking_pk):
    from notifications import emails

    booking = Booking.objects.select_related("member", "gym_class__trainer").filter(pk=booking_pk).first()
    if booking and booking.status == Booking.Status.BOOKED:
        emails.send_booking_confirmation(booking)


def fill_from_waitlist(gym_class, class_date):
    """Give the open spots on this date to the first members in line.

    Call this inside a transaction that already holds the lock on the class.
    """
    waiting = WaitlistEntry.objects.filter(
        gym_class=gym_class, class_date__gte=timezone.localdate()
    )

    # Lock the waiting members in id order, so two promotions cannot block each other.
    list(
        User.objects.select_for_update()
        .filter(pk__in=waiting.values("member"))
        .order_by("pk")
    )

    entries = (
        waiting.filter(class_date=class_date)
        .select_for_update(of=("self",))
        .select_related("member")
        .order_by("joined_at", "id")
    )
    for entry in entries:
        if spots_left(gym_class, class_date) == 0:
            break
        try:
            check_can_book(entry.member, gym_class, class_date)
        except ValidationError:
            # This member can no longer take the spot, so try the next one.
            entry.delete()
            continue
        save_booking(entry.member, gym_class, class_date, from_waitlist=True)
        entry.delete()


def booking_page(request, gym_class, form, class_date, error=None, status=200):
    remaining_spots = spots_left(gym_class, class_date)
    waiting = WaitlistEntry.objects.filter(gym_class=gym_class, class_date=class_date)
    waiting_count = waiting.count()

    if remaining_spots == 0 and not form.errors:
        # This date is full, so suggest the same class a week later.
        form = BookingForm(initial={"class_date": class_date + timedelta(days=7)})

    return render(
        request,
        "training/booking_form.html",
        {
            "form": form,
            "gym_class": gym_class,
            "class_date": class_date,
            "error": error,
            "remaining_spots": remaining_spots,
            "already_booked": Booking.objects.filter(
                member=request.user,
                gym_class=gym_class,
                class_date=class_date,
                status=Booking.Status.BOOKED,
            ).exists(),
            "my_entry": waiting.filter(member=request.user).first(),
            "waiting_count": waiting_count,
            "next_place": waiting_count + 1,
        },
        status=status,
    )


@role_required(User.Role.MEMBER)
def book_class(request, pk):
    gym_class = get_object_or_404(GymClass, pk=pk)
    today = timezone.localdate()
    day_index = next(
        index
        for index, (value, label) in enumerate(GymClass.Day.choices)
        if value == gym_class.day
    )
    days_ahead = (day_index - today.weekday()) % 7
    default_date = today + timedelta(days=days_ahead)
    if (
        days_ahead == 0
        and gym_class.class_time <= timezone.localtime().time()
    ):
        default_date += timedelta(days=7)

    if request.method == "POST":
        form = BookingForm(request.POST)
    else:
        form = BookingForm(
            initial={"class_date": default_date}
        )
    error = None
    if request.method == "POST" and form.is_valid():
        class_date = form.cleaned_data["class_date"]
        try:
            with transaction.atomic():
                # Lock the class first and the member second. Every view that
                # changes bookings uses this order, so they cannot block each other.
                locked_class = GymClass.objects.select_for_update().get(
                    pk=pk
                )
                member = User.objects.select_for_update().get(
                    pk=request.user.pk
                )
                check_can_book(member, locked_class, class_date)
                if spots_left(locked_class, class_date) == 0:
                    raise ValidationError(
                        "Sorry, this class is full."
                    )
                save_booking(member, locked_class, class_date)
                # A member who has a spot does not need a place in line.
                WaitlistEntry.objects.filter(
                    member=member,
                    gym_class=locked_class,
                    class_date=class_date,
                ).delete()
        except ValidationError as exc:
            error = exc.messages[0]
        else:
            return redirect("my_bookings")
    # Show the chosen date if the class runs on it, or the next class if not.
    selected_date = default_date
    if form.is_valid():
        chosen = form.cleaned_data["class_date"]
        if chosen >= today and chosen.weekday() == day_index:
            selected_date = chosen
    return booking_page(request, gym_class, form, selected_date, error)


@require_POST
@role_required(User.Role.MEMBER)
def join_waitlist(request, pk):
    get_object_or_404(GymClass, pk=pk)

    form = BookingForm(request.POST)
    if not form.is_valid():
        return redirect("book_class", pk=pk)
    class_date = form.cleaned_data["class_date"]

    try:
        with transaction.atomic():
            gym_class = GymClass.objects.select_for_update().get(pk=pk)
            member = User.objects.select_for_update().get(pk=request.user.pk)

            check_can_book(member, gym_class, class_date)

            if spots_left(gym_class, class_date) > 0:
                raise ValidationError(
                    "This class has open spots. You can book it now."
                )

            entry, created = WaitlistEntry.objects.get_or_create(
                member=member, gym_class=gym_class, class_date=class_date
            )
            if not created:
                raise ValidationError("You are already on this waitlist.")

    except ValidationError as exc:
        return booking_page(
            request, gym_class, form, class_date, exc.messages[0], status=400
        )

    return redirect("my_bookings")


@require_POST
@role_required(User.Role.MEMBER)
def leave_waitlist(request, pk):
    get_object_or_404(WaitlistEntry, pk=pk, member=request.user).delete()
    return redirect("my_bookings")


def bookings_page(request, error=None, status=200):
    now = timezone.localtime()
    bookings = (
        Booking.objects.filter(member=request.user)
        .select_related("gym_class", "gym_class__trainer")
        .order_by("-class_date")
    )
    # Classes that already started are left out.
    waitlist = (
        WaitlistEntry.objects.filter(
            Q(class_date__gt=now.date())
            | Q(class_date=now.date(), gym_class__class_time__gt=now.time()),
            member=request.user,
        )
        .select_related("gym_class", "gym_class__trainer")
        .order_by("class_date", "gym_class__class_time")
    )

    return render(
        request,
        "training/my_bookings.html",
        {"bookings": bookings, "waitlist": waitlist, "error": error},
        status=status,
    )

@role_required(User.Role.MEMBER)
def my_bookings(request):
    return bookings_page(request)

@require_POST
@role_required(User.Role.MEMBER)
def cancel_booking(request, pk):
    with transaction.atomic():
        # Lock the class before the booking, in the same order as book_class.
        get_object_or_404(
            GymClass.objects.select_for_update(of=("self",)),
            bookings__pk=pk,
        )
        booking = get_object_or_404(
            Booking.objects.select_for_update().select_related(
                "gym_class"
            ),
            pk=pk,
            member=request.user,
            status=Booking.Status.BOOKED,
        )
        class_start = timezone.make_aware(
            datetime.combine(
                booking.class_date,
                booking.gym_class.class_time,
            ),
            timezone.get_current_timezone(),
        )
        cancellation_deadline = (
            class_start - timedelta(hours=2)
        )
        if timezone.now() > cancellation_deadline:
            return bookings_page(
                request,
                "Cancellation is not allowed within 2 hours of the class.",
                status=400,
            )
        booking.status = Booking.Status.CANCELLED
        booking.cancelled_at = timezone.now()
        booking.save(
            update_fields=["status", "cancelled_at"]
        )
        fill_from_waitlist(booking.gym_class, booking.class_date)
    return redirect("my_bookings")


def chart_data(member):
    weights = [
        {"date": log.date.isoformat(), "kg": float(log.weight_kg)}
        for log in member.weight_logs.order_by("date", "id")
    ]
    lifts = {}
    for log in member.lift_logs.select_related("library_exercise").order_by("date", "id"):
        lifts.setdefault(log.display_name, []).append({"date": log.date.isoformat(), "kg": float(log.weight_kg)})
    return {"weights": weights, "lifts": lifts}


def lifted_exercises(lift_logs):
    # One row per exercise with its latest weight, newest first.
    lifted = {}
    for log in lift_logs:
        exercise = log.library_exercise
        if log.display_name in lifted:
            continue
        cover = exercise.cover if exercise else None
        lifted[log.display_name] = {
            "name": log.display_name,
            "kg": str(log.weight_kg),
            "detail": exercise_detail_line(exercise) if exercise else "My own name",
            "image": cover.url if cover else "",
            "barbell": bool(exercise and exercise.equipment == Exercise.Equipment.BARBELL),
            "can_pick": exercise is None or exercise.is_visible,
        }
    return list(lifted.values())


def logbook_entries(weight_logs, lift_logs):
    entries = []
    for log in weight_logs:
        entries.append(
            {
                "name": "Body Weight",
                "is_weight": True,
                "weight_kg": log.weight_kg,
                "date": log.date,
                "created_at": log.created_at,
                "delete_url": reverse("weight_log_delete", args=[log.pk]),
            }
        )
    for log in lift_logs:
        exercise = log.library_exercise
        cover = exercise.cover if exercise else None
        entries.append(
            {
                "name": log.display_name,
                "typed_name": log.exercise if log.exercise != log.display_name else "",
                "url": reverse("exercise_detail", args=[exercise.pk]) if exercise and exercise.is_visible else "",
                "image": cover.url if cover else "",
                "weight_kg": log.weight_kg,
                "date": log.date,
                "created_at": log.created_at,
                "delete_url": reverse("lift_log_delete", args=[log.pk]),
            }
        )
    for entry in entries:
        entry["same_day"] = timezone.localdate(entry["created_at"]) == entry["date"]
    return sorted(entries, key=lambda entry: (entry["date"], entry["created_at"]), reverse=True)


@role_required(User.Role.MEMBER)
def my_progress(request):
    member = request.user
    weight_form = WeightLogForm(prefix="weight")
    lift_form = LiftLogForm(prefix="lift")
    active_form = "weight" if request.GET.get("log") == "weight" else "lift"
    if request.method == "POST":
        kind = request.POST.get("kind")
        active_form = "weight" if kind == "weight" else "lift"
        if kind == "weight":
            weight_form = WeightLogForm(request.POST, prefix="weight")
            form = weight_form
        else:
            lift_form = LiftLogForm(request.POST, prefix="lift")
            form = lift_form
        if form.is_valid():
            log = form.save(commit=False)
            log.member = member
            log.save()
            return redirect("my_progress")

    weight_logs = list(member.weight_logs.all())
    lift_logs = list(member.lift_logs.select_related("library_exercise").prefetch_related("library_exercise__images"))
    change = weight_logs[0].weight_kg - weight_logs[-1].weight_kg if len(weight_logs) > 1 else None
    return render(
        request,
        "training/my_progress.html",
        {
            "weight_form": weight_form,
            "lift_form": lift_form,
            "active_form": active_form,
            "weight_logs": weight_logs,
            "logbook": logbook_entries(weight_logs, lift_logs),
            "lifted": lifted_exercises(lift_logs),
            "latest_weight": weight_logs[0] if weight_logs else None,
            "weight_change": change,
            "attendance": CheckIn.objects.filter(member=member).count(),
            "chart": chart_data(member),
        },
    )


@require_POST
@role_required(User.Role.MEMBER)
def weight_log_delete(request, pk):
    get_object_or_404(WeightLog, pk=pk, member=request.user).delete()
    return redirect("my_progress")


@require_POST
@role_required(User.Role.MEMBER)
def lift_log_delete(request, pk):
    get_object_or_404(LiftLog, pk=pk, member=request.user).delete()
    return redirect("my_progress")


def exercise_detail_line(exercise):
    return f"{exercise.get_muscle_group_display()}, {exercise.get_equipment_display()}"


def library_for(user):
    # Only admins see hidden exercises.
    if user.role == User.Role.ADMIN:
        return Exercise.objects.all()
    return Exercise.objects.filter(is_visible=True)


def search_by_name(exercises, query):
    for word in query.split():
        exercises = exercises.filter(name__icontains=word)
    return exercises


@login_required
def exercise_list(request):
    is_admin = request.user.role == User.Role.ADMIN
    library = library_for(request.user)
    counts = dict(library.order_by().values_list("muscle_group").annotate(Count("id")))
    muscles = [
        {"value": value, "label": label, "count": counts[value]}
        for value, label in Exercise.Muscle.choices
        if value in counts
    ]

    query = request.GET.get("q", "").strip()
    muscle = request.GET.get("muscle", "")
    equipment = request.GET.get("equipment", "")
    status = request.GET.get("status", "")
    exercises = search_by_name(library.prefetch_related("images"), query)
    if muscle:
        exercises = exercises.filter(muscle_group=muscle)
    if equipment:
        exercises = exercises.filter(equipment=equipment)
    if is_admin and status in ("visible", "hidden"):
        exercises = exercises.filter(is_visible=status == "visible")

    return render(
        request,
        "training/exercise_manage.html" if is_admin else "training/exercise_list.html",
        {
            "page": Paginator(exercises, 24).get_page(request.GET.get("page")),
            "total": sum(counts.values()),
            "muscles": muscles,
            "muscle": muscle,
            "query": query,
            "equipment": equipment,
            "equipment_choices": Exercise.Equipment.choices,
            "status": status,
        },
    )


@login_required
def exercise_detail(request, pk):
    exercise = get_object_or_404(library_for(request.user).prefetch_related("images"), pk=pk)
    context = {"exercise": exercise, "images": list(exercise.images.all())}
    if request.user.role == User.Role.MEMBER:
        context["lift_form"] = LiftLogForm(prefix="lift")
        context["last_lift"] = request.user.lift_logs.filter(library_exercise=exercise).first()
    return render(request, "training/exercise_detail.html", context)


@role_required(User.Role.MEMBER)
def exercise_search(request):
    query = request.GET.get("q", "").strip()
    if not query:
        return JsonResponse({"results": []})
    exercises = search_by_name(library_for(request.user), query).prefetch_related("images")
    results = []
    for exercise in exercises.order_by(Length("name"), "name")[:8]:
        cover = exercise.cover
        results.append(
            {
                "name": exercise.name,
                "detail": exercise_detail_line(exercise),
                "image": cover.url if cover else "",
            }
        )
    return JsonResponse({"results": results})


def save_exercise_form(request, exercise):
    form = ExerciseForm(request.POST or None, request.FILES or None, instance=exercise)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            saved = form.save()
            remove_ids = [pk for pk in request.POST.getlist("remove_images") if pk.isdecimal()]
            form.save_images(saved, remove_ids)
        return redirect("exercise_detail", pk=saved.pk)
    is_new = exercise is None
    return render(
        request,
        "training/exercise_form.html",
        {
            "form": form,
            "is_new": is_new,
            "exercise": None if is_new else Exercise.objects.prefetch_related("images").get(pk=exercise.pk),
            "images": [] if is_new else list(exercise.images.all()),
        },
    )


@role_required(User.Role.ADMIN)
def exercise_create(request):
    return save_exercise_form(request, None)


@role_required(User.Role.ADMIN)
def exercise_edit(request, pk):
    return save_exercise_form(request, get_object_or_404(Exercise, pk=pk))


@require_POST
@role_required(User.Role.ADMIN)
def exercise_visibility(request):
    ids = [pk for pk in request.POST.getlist("ids") if pk.isdecimal()]
    action = request.POST.get("action")
    if action in ("hide", "show"):
        Exercise.objects.filter(pk__in=ids).update(is_visible=action == "show")
    return redirect(f"{reverse('exercise_list')}?{request.GET.urlencode()}")


@role_required(User.Role.ADMIN)
def old_lift_names(request):
    # Lists the names members typed themselves, so an admin can link them to the library.
    unlinked = LiftLog.objects.filter(library_exercise=None)
    error = None
    if request.method == "POST":
        library_name = request.POST.get("library_name", "").strip()
        exercise = Exercise.objects.filter(is_visible=True, name__iexact=library_name).first()
        if exercise:
            unlinked.filter(exercise=request.POST.get("typed_name", "")).update(library_exercise=exercise)
            return redirect("old_lift_names")
        error = "Pick an exercise from the library list."
    return render(
        request,
        "training/old_lift_names.html",
        {
            "names": unlinked.order_by().values("exercise").annotate(entries=Count("id")).order_by("-entries", "exercise"),
            "library_names": Exercise.objects.filter(is_visible=True).values_list("name", flat=True),
            "error": error,
        },
    )


def conversation_page(request, member, trainer):
    form = MessageForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        message = form.save(commit=False)
        message.member = member
        message.trainer = trainer
        message.sender = request.user
        message.save()
        return redirect(request.path)

    chat = Message.objects.filter(member=member, trainer=trainer)
    chat.filter(read_at__isnull=True).exclude(sender=request.user).update(read_at=timezone.now())
    other = trainer if request.user == member else member
    return render(
        request,
        "training/messages.html",
        {"form": form, "chat": chat, "other": other, "member": member},
    )


@role_required(User.Role.MEMBER)
def my_messages(request):
    assignment = TrainerAssignment.objects.filter(member=request.user).select_related("trainer").first()
    if assignment is None:
        return render(request, "training/messages.html", {"other": None})
    return conversation_page(request, request.user, assignment.trainer)


@role_required(User.Role.TRAINER)
def member_messages(request, member_id):
    member = get_my_member(request, member_id)
    return conversation_page(request, member, request.user)
