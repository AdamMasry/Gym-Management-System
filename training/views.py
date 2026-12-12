from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from datetime import datetime, timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from memberships.models import CheckIn, Membership

from accounts.models import User
from accounts.permissions import role_required

from .forms import (
    AssignTrainerForm,
    BookingForm,
    ExerciseFormSet,
    GymClassForm,
    LiftLogForm,
    TrainerProfileForm,
    WeightLogForm,
    WorkoutPlanForm,
)
from .models import Booking, GymClass, LiftLog, TrainerAssignment, TrainerProfile, WeightLog, WorkoutPlan


@login_required
def trainer_list(request):
    profiles = TrainerProfile.objects.filter(user__is_active=True).select_related("user")
    return render(request, "training/trainer_list.html", {"profiles": profiles})


@login_required
def trainer_detail(request, pk):
    profile = get_object_or_404(TrainerProfile, pk=pk, user__is_active=True)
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
    assignments = (
        request.user.assigned_members.filter(member__is_active=True)
        .select_related("member")
        .order_by("member__first_name")
    )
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
            form.save()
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

                # Prevent simultaneous bookings by the same member.
                member = User.objects.select_for_update().get(
                    pk=request.user.pk
                )

                # Protect class capacity against concurrent bookings.
                locked_class = GymClass.objects.select_for_update().get(
                    pk=pk
                )

                if class_date < timezone.localdate():
                    raise ValidationError(
                        "You cannot book a class in the past."
                    )

                day_map = {
                    value: index
                    for index, (value, label)
                    in enumerate(GymClass.Day.choices)
                }

                if class_date.weekday() != day_map[locked_class.day]:
                    raise ValidationError(
                        "Please select a date that matches the class day."
                    )

                class_start = timezone.make_aware(
                    datetime.combine(
                        class_date,
                        locked_class.class_time,
                    ),
                    timezone.get_current_timezone(),
                )

                if class_start <= timezone.now():
                    raise ValidationError(
                        "This class has already started."
                    )

                # Check active membership.
                membership = Membership.objects.filter(
                    member=member
                ).first()

                if (
                    membership is None
                    or membership.status != Membership.Status.ACTIVE
                ):
                    raise ValidationError(
                        "You need an active membership to book a class."
                    )

                # Check for an existing booking.
                existing_booking = Booking.objects.filter(
                    member=member,
                    gym_class=locked_class,
                    class_date=class_date,
                ).first()

                if (
                    existing_booking
                    and existing_booking.status == Booking.Status.BOOKED
                ):
                    raise ValidationError(
                        "You have already booked this class."
                    )

                # Check available capacity.
                booked_count = Booking.objects.filter(
                    gym_class=locked_class,
                    class_date=class_date,
                    status=Booking.Status.BOOKED,
                ).count()

                if booked_count >= locked_class.capacity:
                    raise ValidationError(
                        "Sorry, this class is full."
                    )

                # Check overlapping bookings.
                new_end = class_start + timedelta(
                    minutes=locked_class.duration_minutes
                )

                other_bookings = Booking.objects.filter(
                    member=member,
                    class_date=class_date,
                    status=Booking.Status.BOOKED,
                ).select_related("gym_class")

                for booking in other_bookings:

                    other_start = timezone.make_aware(
                        datetime.combine(
                            booking.class_date,
                            booking.gym_class.class_time,
                        ),
                        timezone.get_current_timezone(),
                    )

                    other_end = other_start + timedelta(
                        minutes=booking.gym_class.duration_minutes
                    )

                    if (
                        class_start < other_end
                        and other_start < new_end
                    ):
                        raise ValidationError(
                            "This class overlaps another booking."
                        )

                # Create or reactivate the booking.
                if existing_booking:
                    existing_booking.status = Booking.Status.BOOKED
                    existing_booking.cancelled_at = None
                    existing_booking.save(
                        update_fields=["status", "cancelled_at"]
                    )
                else:
                    Booking.objects.create(
                        member=member,
                        gym_class=locked_class,
                        class_date=class_date,
                    )

        except ValidationError as exc:
            error = exc.messages[0]

        else:
            return redirect("my_bookings")

    selected_date = (
        form.cleaned_data.get("class_date", default_date)
        if form.is_valid()
        else default_date
    )

    booked_count = Booking.objects.filter(
        gym_class=gym_class,
        class_date=selected_date,
        status=Booking.Status.BOOKED,
    ).count()

    remaining_spots = max(
        0,
        gym_class.capacity - booked_count,
    )

    return render(
        request,
        "training/booking_form.html",
        {
            "form": form,
            "gym_class": gym_class,
            "error": error,
            "remaining_spots": remaining_spots,
        },
    )

@role_required(User.Role.MEMBER)
def my_bookings(request):
    bookings = (
        Booking.objects
        .filter(member=request.user)
        .select_related("gym_class", "gym_class__trainer")
        .order_by("-class_date")
    )

    return render(
        request,
        "training/my_bookings.html",
        {"bookings": bookings},
    )

@require_POST
@role_required(User.Role.MEMBER)
def cancel_booking(request, pk):

    with transaction.atomic():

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

            bookings = Booking.objects.filter(
                member=request.user
            ).select_related("gym_class", "gym_class__trainer")

            return render(
                request,
                "training/my_bookings.html",
                {
                    "bookings": bookings,
                    "error": (
                        "Cancellation is not allowed within "
                        "2 hours of the class."
                    ),
                },
                status=400,
            )

        booking.status = Booking.Status.CANCELLED
        booking.cancelled_at = timezone.now()

        booking.save(
            update_fields=["status", "cancelled_at"]
        )

    return redirect("my_bookings")


def chart_data(member):
    weights = [
        {"date": log.date.isoformat(), "kg": float(log.weight_kg)}
        for log in member.weight_logs.order_by("date", "id")
    ]
    lifts = {}
    for log in member.lift_logs.order_by("date", "id"):
        lifts.setdefault(log.exercise, []).append({"date": log.date.isoformat(), "kg": float(log.weight_kg)})
    return {"weights": weights, "lifts": lifts}


@role_required(User.Role.MEMBER)
def my_progress(request):
    member = request.user
    weight_form = WeightLogForm(prefix="weight")
    lift_form = LiftLogForm(prefix="lift")
    if request.method == "POST":
        kind = request.POST.get("kind")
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
    lift_logs = member.lift_logs.all()
    change = weight_logs[0].weight_kg - weight_logs[-1].weight_kg if len(weight_logs) > 1 else None
    return render(
        request,
        "training/my_progress.html",
        {
            "weight_form": weight_form,
            "lift_form": lift_form,
            "weight_logs": weight_logs,
            "lift_logs": lift_logs,
            "latest_weight": weight_logs[0] if weight_logs else None,
            "weight_change": change,
            "exercise_names": sorted({log.exercise for log in lift_logs}),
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
