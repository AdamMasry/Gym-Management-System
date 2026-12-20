from django.forms.models import model_to_dict
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.models import User
from accounts.permissions import role_required

from .forms import CalculatorForm, TargetWeightForm, WeightEntryForm
from .models import TargetWeight, WeightEntry


def weight_progress(entries, target):
    """The numbers next to the chart. Entries are newest first."""
    latest, first = entries[0], entries[-1]
    change = latest.weight_kg - first.weight_kg
    progress = {"latest": latest, "first": first, "change": abs(change), "is_down": change < 0}
    if target is not None:
        total = first.weight_kg - target
        left = latest.weight_kg - target
        if total < 0:
            # The member wants to gain weight.
            total, left = -total, -left
        elif total == 0:
            left = abs(left)
        progress["left"] = max(left, 0)
        if total:
            progress["percent"] = round(min(max((total - left) / total, 0), 1) * 100)
        else:
            progress["percent"] = 0 if left else 100
    return progress


def weight_context(member):
    entries = list(member.health_weights.all())
    saved_target = TargetWeight.objects.filter(member=member).first()
    target = saved_target.target_kg if saved_target else None
    return {
        "entries": entries,
        "target": target,
        "progress": weight_progress(entries, target) if entries else None,
        "chart": {
            "weights": [
                {"date": entry.date.isoformat(), "kg": float(entry.weight_kg)} for entry in reversed(entries)
            ],
            "target": float(target) if target is not None else None,
        },
    }


@role_required(User.Role.MEMBER)
def home(request):
    latest = request.user.health_results.first()
    if request.method == "POST":
        form = CalculatorForm(request.POST)
        if form.is_valid():
            result = form.save(commit=False)
            result.member = request.user
            result.calculate()
            result.save()
            return redirect(f"{reverse('health_home')}#result")
    else:
        # Fill the form with the last details, so only the changes need typing.
        initial = model_to_dict(latest, fields=CalculatorForm.Meta.fields) if latest else None
        form = CalculatorForm(initial=initial)
    return render(
        request,
        "health/home.html",
        {"form": form, "result": latest, **weight_context(request.user)},
    )


@role_required(User.Role.MEMBER)
def result_list(request):
    return render(request, "health/result_list.html", {"results": request.user.health_results.all()})


@role_required(User.Role.MEMBER)
def result_detail(request, pk):
    result = get_object_or_404(request.user.health_results, pk=pk)
    return render(request, "health/result_detail.html", {"result": result})


def weight_page(request, weight_form=None, target_form=None):
    context = weight_context(request.user)
    return render(
        request,
        "health/weight_log.html",
        {
            **context,
            "weight_form": weight_form or WeightEntryForm(),
            "target_form": target_form or TargetWeightForm(initial={"target_kg": context["target"]}),
            "result": request.user.health_results.first(),
        },
    )


@role_required(User.Role.MEMBER)
def weight_log(request):
    if request.method == "POST":
        form = WeightEntryForm(request.POST)
        if not form.is_valid():
            return weight_page(request, weight_form=form)
        # A second entry on the same day replaces the first.
        WeightEntry.objects.update_or_create(
            member=request.user,
            date=form.cleaned_data["date"],
            defaults={"weight_kg": form.cleaned_data["weight_kg"]},
        )
        return redirect("health_weight")
    return weight_page(request)


@require_POST
@role_required(User.Role.MEMBER)
def target_save(request):
    form = TargetWeightForm(request.POST)
    if not form.is_valid():
        return weight_page(request, target_form=form)
    target_kg = form.cleaned_data["target_kg"]
    if target_kg is None:
        TargetWeight.objects.filter(member=request.user).delete()
    else:
        TargetWeight.objects.update_or_create(member=request.user, defaults={"target_kg": target_kg})
    return redirect("health_weight")


@require_POST
@role_required(User.Role.MEMBER)
def weight_delete(request, pk):
    get_object_or_404(WeightEntry, pk=pk, member=request.user).delete()
    return redirect("health_weight")


@role_required(User.Role.ADMIN, User.Role.TRAINER)
def member_health(request, member_id):
    members = User.objects.filter(role=User.Role.MEMBER)
    if request.user.role == User.Role.TRAINER:
        members = members.filter(trainer_assignment__trainer=request.user)
    member = get_object_or_404(members, pk=member_id)
    return render(
        request,
        "health/member_health.html",
        {"member": member, "result": member.health_results.first(), **weight_context(member)},
    )
