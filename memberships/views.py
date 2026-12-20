
from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F, ProtectedError
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from accounts.models import User
from accounts.permissions import admin_required, role_required, staff_required

from . import checkin, desk
from .forms import (
    FreezeForm,
    MembershipPlanForm,
    SubscribeForm,
    PaymentMethodForm,
    PromoCodeForm,
)
from .models import CheckIn, Membership, MembershipPlan, Payment, PromoCode


@login_required
def plan_list(request):
    plans = MembershipPlan.objects.all()

    if request.user.role != User.Role.ADMIN:
        plans = plans.filter(is_active=True)

    return render(
        request,
        "memberships/plan_list.html",
        {"plans": plans},
    )


@admin_required
def plan_create(request):
    if request.method == "POST":
        form = MembershipPlanForm(request.POST)

        if form.is_valid():
            form.save()
            return redirect("plan_list")
    else:
        form = MembershipPlanForm()

    return render(
        request,
        "memberships/plan_form.html",
        {"form": form, "is_new": True},
    )


@admin_required
def plan_edit(request, pk):
    plan = get_object_or_404(MembershipPlan, pk=pk)

    if request.method == "POST":
        form = MembershipPlanForm(request.POST, instance=plan)

        if form.is_valid():
            form.save()
            return redirect("plan_list")
    else:
        form = MembershipPlanForm(instance=plan)

    return render(
        request,
        "memberships/plan_form.html",
        {"form": form, "is_new": False},
    )


@require_POST
@admin_required
def plan_delete(request, pk):
    plan = get_object_or_404(MembershipPlan, pk=pk)

    try:
        plan.delete()
    except ProtectedError:
        return render(
            request,
            "memberships/plan_list.html",
            {
                "plans": MembershipPlan.objects.all(),
                "error": (
                    f"The plan {plan.name} has members and cannot be "
                    "deleted. Mark it inactive instead."
                ),
            },
        )

    return redirect("plan_list")


@admin_required
def promo_code_list(request):
    promo_codes = PromoCode.objects.all()
    return render(
        request,
        "memberships/promo_code_list.html",
        {"promo_codes": promo_codes},
    )


@admin_required
def promo_code_create(request):
    if request.method == "POST":
        form = PromoCodeForm(request.POST)
        if form.is_valid():
            form.save()
            return redirect("promo_code_list")
    else:
        form = PromoCodeForm()

    return render(
        request,
        "memberships/promo_code_form.html",
        {"form": form, "is_new": True},
    )


@admin_required
def promo_code_edit(request, pk):
    promo_code = get_object_or_404(PromoCode, pk=pk)

    if request.method == "POST":
        form = PromoCodeForm(request.POST, instance=promo_code)
        if form.is_valid():
            form.save()
            return redirect("promo_code_list")
    else:
        form = PromoCodeForm(instance=promo_code)

    return render(
        request,
        "memberships/promo_code_form.html",
        {"form": form, "is_new": False, "promo_code": promo_code},
    )


def membership_days(membership):
    today = timezone.localdate()
    total_days = max((membership.end_date - membership.start_date).days, 1)
    used_days = min(max((today - membership.start_date).days, 0), total_days)
    return {
        "total_days": total_days,
        "used_days": used_days,
        "days_left": max((membership.end_date - today).days, 0),
        "used_percent": round(used_days * 100 / total_days),
    }


@role_required(User.Role.MEMBER)
def my_membership(request):
    membership = (
        Membership.objects
        .filter(member=request.user)
        .select_related("plan")
        .first()
    )

    payment_form = PaymentMethodForm()
    context = {"membership": membership, "payment_form": payment_form}

    if membership:
        context.update(membership_days(membership))

    return render(request, "memberships/my_membership.html", context)


@role_required(User.Role.MEMBER)
def subscribe(request):
    if request.method == "POST":
        form = SubscribeForm(request.POST)

        if form.is_valid():
            plan = form.cleaned_data["plan"]
            payment_method = form.cleaned_data["payment_method"]
            promo_code_text = form.cleaned_data["promo_code"]

            promo_validation_error = False

            try:
                with transaction.atomic():
                    promo = None
                    discount_amount = 0

                    if promo_code_text:
                        promo_validation_error = True
                        try:
                            promo = PromoCode.objects.get(code=promo_code_text)
                        except PromoCode.DoesNotExist:
                            raise ValidationError(
                                "This promo code is no longer available."
                            )

                        discount_amount = promo.calculate_discount(plan.price)

                        # Atomically reserve one use. This prevents two
                        # simultaneous checkouts from exceeding max_uses.
                        updated = PromoCode.objects.filter(
                            pk=promo.pk,
                            is_active=True,
                            expiry_date__gte=timezone.localdate(),
                            used_count__lt=F("max_uses"),
                        ).update(used_count=F("used_count") + 1)

                        if updated != 1:
                            raise ValidationError(
                                "This promo code is no longer available."
                            )

                        promo_validation_error = False

                    membership = Membership.subscribe(request.user, plan)

                    payment = Payment(
                        member=request.user,
                        membership=membership,
                        plan=plan,
                        amount=plan.price - discount_amount,
                        discount_amount=discount_amount,
                        promo_code=promo,
                        payment_method=payment_method,
                    )
                    payment.full_clean()
                    payment.save()

            except ValidationError as error:
                message = error.messages[0]
                if promo_validation_error:
                    form.add_error("promo_code", message)
                else:
                    form.add_error(None, message)

            except Exception:
                form.add_error(
                    None,
                    "The payment could not be recorded. Please try again.",
                )

            else:
                return redirect("my_membership")

    else:
        form = SubscribeForm()

    return render(
        request,
        "memberships/subscribe.html",
        {"form": form},
    )


@require_POST
@role_required(User.Role.MEMBER)
def renew_membership(request):
    membership = get_object_or_404(
        Membership.objects.select_related("plan"),
        member=request.user,
    )

    form = PaymentMethodForm(request.POST)

    if not form.is_valid():
        return render(
            request,
            "memberships/my_membership.html",
            {
                "membership": membership,
                "payment_form": form,
                **membership_days(membership),
            },
        )

    try:
        with transaction.atomic():
            membership.renew()

            payment = Payment(
                member=request.user,
                membership=membership,
                plan=membership.plan,
                amount=membership.plan.price,
                payment_method=form.cleaned_data["payment_method"],
            )
            payment.full_clean()
            payment.save()

    except ValidationError as error:
        return render(
            request,
            "memberships/my_membership.html",
            {
                "membership": membership,
                "payment_form": form,
                "error": error.messages[0],
                **membership_days(membership),
            },
        )

    except Exception:
        return render(
            request,
            "memberships/my_membership.html",
            {
                "membership": membership,
                "payment_form": form,
                "error": "The payment could not be recorded. Please try again.",
                **membership_days(membership),
            },
        )

    return redirect("my_membership")


@role_required(User.Role.MEMBER)
def freeze_membership(request):
    membership = get_object_or_404(
        Membership.objects.select_related("plan"),
        member=request.user,
    )

    if request.method == "POST":
        form = FreezeForm(request.POST)

        if form.is_valid():
            try:
                membership.freeze(form.cleaned_data["days"])
            except ValidationError as error:
                form.add_error(None, error.messages[0])
            else:
                return redirect("my_membership")
    else:
        form = FreezeForm()

    return render(
        request,
        "memberships/freeze.html",
        {"form": form, "membership": membership},
    )


@staff_required
def membership_list(request):
    memberships = (
        Membership.objects
        .select_related("member", "plan")
        .order_by("member__first_name")
    )

    return render(
        request,
        "memberships/membership_list.html",
        {"memberships": memberships},
    )


@role_required(User.Role.MEMBER)
def payment_history(request):
    payments = (
        Payment.objects
        .filter(member=request.user)
        .select_related("plan", "membership", "promo_code")
    )

    return render(
        request,
        "memberships/payment_history.html",
        {"payments": payments},
    )


@role_required(User.Role.MEMBER)
def invoice_detail(request, pk):
    payment = get_object_or_404(
        Payment.objects.select_related(
            "member", "plan", "membership", "promo_code"
        ),
        pk=pk,
        member=request.user,
    )

    return render(
        request,
        "memberships/invoice.html",
        {"payment": payment},
    )


@staff_required
def check_in(request):
    result = None

    if request.method == "POST":
        result = checkin.check_in_by_text(request.POST.get("code", ""), request.user)

    recent = CheckIn.objects.filter(
        checked_at__date=timezone.localdate(),
    ).select_related("member")[:10]

    return render(
        request,
        "memberships/check_in.html",
        {"result": result, "recent": recent},
    )


@never_cache
@role_required(User.Role.MEMBER)
def my_check_in(request):
    code = checkin.make_code(request.user)

    return render(
        request,
        "memberships/my_check_in.html",
        {"qr_svg": checkin.qr_svg(code)},
    )


@never_cache
@role_required(User.Role.MEMBER)
def my_check_in_status(request):
    since = timezone.now() - checkin.RECENT_WINDOW
    last = CheckIn.objects.filter(
        member=request.user,
        checked_at__gte=since,
    ).first()

    checked_in_at = None
    if last:
        checked_in_at = timezone.localtime(last.checked_at).strftime("%H:%M")

    return JsonResponse({"checked_in_at": checked_in_at})


@never_cache
@staff_required
def desk_feed(request):
    """The list on the receptionist's home page, loaded again every few seconds."""
    return render(request, "memberships/desk_feed.html", desk.feed_context())


@never_cache
@staff_required
def record_payment(request):
    data = request.POST if request.method == "POST" else request.GET
    text = data.get("member", "").strip()
    context = {"query": text}

    paid = request.GET.get("paid", "")
    if paid.isdecimal() and len(paid) <= 12:
        context["paid"] = (
            Payment.objects.filter(pk=int(paid))
            .select_related("member", "membership", "plan")
            .first()
        )

    if text:
        member, error = checkin.find_member(text)
        if member is None or member.role != User.Role.MEMBER:
            context["error"] = error or "No member found for this code, email or ID"
        else:
            membership = (
                Membership.objects.filter(member=member).select_related("plan").first()
            )
            renewing = desk.is_current(membership)
            form_class = PaymentMethodForm if renewing else SubscribeForm

            if request.method == "POST":
                form = form_class(request.POST)
                if form.is_valid():
                    try:
                        payment = desk.take_payment(
                            member, request.POST.get("end_date", ""), **form.cleaned_data
                        )
                    except ValidationError as error:
                        form.add_error(None, error.messages[0])
                    else:
                        return redirect(f"{reverse('record_payment')}?paid={payment.pk}")
            else:
                form = form_class(
                    initial={"plan": membership.plan_id} if membership else None
                )

            context.update({
                "member": member,
                "membership": membership,
                "renewing": renewing,
                "end_date": desk.end_date_text(membership),
                "form": form,
            })
            if renewing:
                context["new_end_date"] = membership.end_date + timedelta(
                    days=membership.plan.duration_days
                )

    return render(request, "memberships/record_payment.html", context)
