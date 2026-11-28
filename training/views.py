from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.models import User
from accounts.permissions import role_required

from .forms import AssignTrainerForm, ExerciseFormSet, GymClassForm, TrainerProfileForm, WorkoutPlanForm
from .models import GymClass, TrainerAssignment, TrainerProfile, WorkoutPlan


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
