
from datetime import timedelta
from io import BytesIO
import json

from PIL import Image

from django.contrib.auth.decorators import login_required
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F, ProtectedError
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST
from django.views.decorators.csrf import csrf_exempt

from accounts.models import User
from accounts.permissions import admin_required, role_required, staff_required

from . import checkin, desk, payments
from .forms import (
    FreezeForm,
    MembershipPlanForm,
    SubscribeForm,
    PaymentMethodForm,
    PromoCodeForm,
    RenewForm,
    ScreenshotForm,
)
from .models import CheckIn, Membership, MembershipPlan, Payment, PromoCode, TransferScreenshot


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
    all_codes = PromoCode.objects.select_related("member")
    who = request.GET.get("who", "")
    promo_codes = all_codes
    if who == "everyone":
        promo_codes = all_codes.filter(member__isnull=True)
    elif who == "member":
        promo_codes = all_codes.filter(member__isnull=False)
    return render(
        request,
        "memberships/promo_code_list.html",
        {
            "promo_codes": promo_codes,
            "who": who,
            "count_all": all_codes.count(),
            "count_everyone": all_codes.filter(member__isnull=True).count(),
            "count_member": all_codes.filter(member__isnull=False).count(),
        },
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


def promo_preview(code, plan, member):
    """What the renew panel shows for a typed code: (preview, error)."""
    code = (code or "").strip().upper()
    if not code:
        return None, ""
    promo = PromoCode.objects.filter(code=code).first()
    if promo is None:
        return None, "This promo code does not exist."
    try:
        discount = promo.calculate_discount(plan.price, member)
    except ValidationError as error:
        return None, error.messages[0]
    return {
        "code": promo.code,
        "promo": promo,
        "discount": discount,
        "total": plan.price - discount,
        "only_you": promo.member_id is not None,
    }, ""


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


def pay_number(method):
    if method == Payment.PaymentMethod.INSTAPAY:
        return settings.INSTAPAY_NUMBER
    if method == Payment.PaymentMethod.EWALLET:
        return settings.EWALLET_NUMBER
    return ""


def close_open_payments_or_message(member, form):
    try:
        payments.close_open_payments(member)
    except ValidationError as error:
        form.add_error(None, error.messages[0])
        return False
    return True


def create_checkout(request, payment, form):
    if payment.status != Payment.Status.PENDING:
        return None
    if not payment.member.phone:
        form.add_error(None, "Add your phone number in your profile first.")
        payments.mark_failed(payment)
        return None
    from . import paymob
    webhook_url = request.build_absolute_uri(reverse("paymob_webhook"))
    return_url = request.build_absolute_uri(reverse("payment_return"))
    try:
        return paymob.create_checkout(payment, webhook_url, return_url)
    except paymob.PaymobError:
        payments.mark_failed(payment)
        form.add_error(
            None,
            "Online payment is not available right now. Choose another method.",
        )
        return None


@role_required(User.Role.MEMBER)
def my_membership(request):
    payments.expire_abandoned()
    membership = (
        Membership.objects
        .filter(member=request.user)
        .select_related("plan")
        .first()
    )

    payment_form = RenewForm(
        methods=payments.member_methods(),
        member=request.user,
        plan=membership.plan if membership else None,
    )
    payment = None
    payment_id = request.GET.get("payment", "")
    if payment_id.isdecimal():
        payment = (
            Payment.objects
            .filter(pk=int(payment_id), member=request.user)
            .select_related("member", "plan", "promo_code")
            .annotate(screenshot_at=F("screenshot__uploaded_at"))
            .first()
        )
    if payment is None:
        payment = payments.open_payment(request.user)

    context = {
        "membership": membership,
        "payment_form": payment_form,
        "payment": payment,
        "pay_number": pay_number,
        "instapay_number": settings.INSTAPAY_NUMBER,
        "ewallet_number": settings.EWALLET_NUMBER,
        "screenshot_form": ScreenshotForm(),
    }

    if membership:
        context.update(membership_days(membership))
        typed = request.GET.get("promo_code", "")
        preview, promo_error = promo_preview(typed, membership.plan, request.user)
        context.update({
            "promo_preview": preview,
            "promo_error": promo_error,
            "promo_typed": typed.strip().upper(),
        })

    failed_transfer = (
        Payment.objects
        .filter(
            member=request.user,
            status=Payment.Status.FAILED,
            payment_method__in=payments.TRANSFER_METHODS,
            screenshot__isnull=False,
        )
        .order_by("-payment_date")
        .first()
    )
    newest_failed = (
        Payment.objects
        .filter(member=request.user, status=Payment.Status.FAILED)
        .order_by("-payment_date")
        .first()
    )
    if failed_transfer and newest_failed == failed_transfer:
        context["transfer_failed"] = True

    return render(request, "memberships/my_membership.html", context)


@role_required(User.Role.MEMBER)
def subscribe(request):
    payments.expire_abandoned()
    if request.method == "POST":
        form = SubscribeForm(
            request.POST,
            methods=payments.member_methods(),
            member=request.user,
        )
        close_open_payments_or_message(request.user, form)

        if form.is_valid() and not form.non_field_errors():
            plan = form.cleaned_data["plan"]
            payment_method = form.cleaned_data["payment_method"]
            promo_code_text = form.cleaned_data["promo_code"]
            if (
                payment_method == Payment.PaymentMethod.ONLINE
                and not request.user.phone
            ):
                form.add_error(
                    None,
                    "Add your phone number in your profile first.",
                )
            else:
                try:
                    with transaction.atomic():
                        payment = payments.start_payment(
                            request.user,
                            plan,
                            payment_method,
                            promo_code=promo_code_text,
                        )

                except ValidationError as error:
                    message = error.messages[0]
                    if isinstance(error, payments.PromoCodeError):
                        form.add_error("promo_code", message)
                    else:
                        form.add_error(None, message)

                except Exception:
                    form.add_error(
                        None,
                        "The payment could not be recorded. Please try again.",
                    )

                else:
                    # A 100% promo code makes the payment Paid at once,
                    # so there is nothing to pay on Paymob.
                    if payment.status == Payment.Status.PAID:
                        return redirect("my_membership")
                    if payment.payment_method == Payment.PaymentMethod.ONLINE:
                        checkout = create_checkout(request, payment, form)
                        if checkout:
                            return redirect(checkout)
                        return render(
                            request,
                            "memberships/subscribe.html",
                            {"form": form},
                        )
                    return redirect("my_membership")

    else:
        form = SubscribeForm(
            methods=payments.member_methods(),
            member=request.user,
            initial={"promo_code": request.GET.get("code", "").strip().upper()},
        )

    return render(
        request,
        "memberships/subscribe.html",
        {"form": form},
    )


def renew_page(request, membership, form, error=None):
    """Shows My Membership again with the renew form and its errors."""
    promo_errors = form.errors.get("promo_code") if form.is_bound else None
    return render(
        request,
        "memberships/my_membership.html",
        {
            "membership": membership,
            "payment_form": form,
            "error": error,
            "promo_error": promo_errors[0] if promo_errors else "",
            "promo_typed": (form.data.get("promo_code", "") if form.is_bound else "").strip().upper(),
            **membership_days(membership),
        },
    )


@require_POST
@role_required(User.Role.MEMBER)
def renew_membership(request):
    payments.expire_abandoned()
    membership = get_object_or_404(
        Membership.objects.select_related("plan"),
        member=request.user,
    )

    form = RenewForm(
        request.POST,
        methods=payments.member_methods(),
        member=request.user,
        plan=membership.plan,
    )
    close_open_payments_or_message(request.user, form)

    if not form.is_valid() or form.non_field_errors():
        error = form.non_field_errors()[0] if form.non_field_errors() else None
        return renew_page(request, membership, form, error)

    payment_method = form.cleaned_data["payment_method"]
    if (
        payment_method == Payment.PaymentMethod.ONLINE
        and not request.user.phone
    ):
        form.add_error(None, "Add your phone number in your profile first.")
        return renew_page(
            request, membership, form,
            "Add your phone number in your profile first.",
        )

    try:
        with transaction.atomic():
            payment = payments.start_payment(
                request.user,
                membership.plan,
                payment_method,
                renewing=True,
                promo_code=form.cleaned_data["promo_code"],
            )

    except payments.PromoCodeError as error:
        form.add_error("promo_code", error.messages[0])
        return renew_page(request, membership, form)

    except ValidationError as error:
        return renew_page(request, membership, form, error.messages[0])

    except Exception:
        return renew_page(
            request, membership, form,
            "The payment could not be recorded. Please try again.",
        )

    # A 100% promo code makes the payment Paid at once,
    # so there is nothing to pay on Paymob.
    if payment.status == Payment.Status.PAID:
        return redirect("my_membership")
    if payment.payment_method == Payment.PaymentMethod.ONLINE:
        checkout = create_checkout(request, payment, form)
        if checkout:
            return redirect(checkout)
        return renew_page(
            request, membership, form,
            form.non_field_errors()[0]
            if form.non_field_errors()
            else "Online payment is not available right now.",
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
    payments.expire_abandoned()
    history = (
        Payment.objects
        .filter(member=request.user)
        .select_related("plan", "membership", "promo_code")
    )

    return render(
        request,
        "memberships/payment_history.html",
        {"payments": history},
    )


@require_POST
@role_required(User.Role.MEMBER)
def payment_upload(request, pk):
    payment = get_object_or_404(Payment, pk=pk, member=request.user)
    form = ScreenshotForm(request.POST, request.FILES)
    try:
        with transaction.atomic():
            user = User.objects.select_for_update().get(pk=request.user.pk)
            locked = (
                Payment.objects
                .select_for_update()
                .get(pk=payment.pk, member=user)
            )
            if (
                locked.status != Payment.Status.PENDING
                or locked.payment_method not in payments.TRANSFER_METHODS
                or TransferScreenshot.objects.filter(payment=locked).exists()
            ):
                return redirect("my_membership")
            if not form.is_valid():
                return render(
                    request,
                    "memberships/my_membership.html",
                    {
                        "membership": (
                            Membership.objects
                            .filter(member=request.user)
                            .select_related("plan")
                            .first()
                        ),
                        "payment": locked,
                        "payment_form": RenewForm(
                            methods=payments.member_methods()
                        ),
                        "screenshot_form": form,
                        "screenshot_error": form.errors.get("image", [""])[0],
                    },
                )
            uploaded = form.cleaned_data["image"]
            uploaded.seek(0)
            raw = uploaded.read()
            with Image.open(BytesIO(raw)) as opened:
                image_format = opened.format
            content_type = (
                "image/png" if image_format == "PNG" else "image/jpeg"
            )
            TransferScreenshot.objects.create(
                payment=locked,
                image=raw,
                content_type=content_type,
            )
    except ValidationError:
        pass
    return redirect("my_membership")


@require_POST
@role_required(User.Role.MEMBER)
def payment_cancel(request, pk):
    payment = get_object_or_404(Payment, pk=pk, member=request.user)
    if not payments.is_waiting(payment):
        payments.mark_failed(payment)
    return redirect("my_membership")


@never_cache
@role_required(User.Role.ADMIN, User.Role.MEMBER)
def payment_screenshot(request, pk):
    payment = get_object_or_404(Payment, pk=pk)
    if request.user.role == User.Role.MEMBER and payment.member_id != request.user.pk:
        raise Http404
    shot = get_object_or_404(TransferScreenshot, payment=payment)
    return HttpResponse(bytes(shot.image), content_type=shot.content_type)


@admin_required
def pending_payments(request):
    payments.expire_abandoned()
    return render(
        request,
        "memberships/pending_payments.html",
        {"payments": payments.waiting_payments()},
    )


@require_POST
@admin_required
def payment_approve(request, pk):
    get_object_or_404(Payment, pk=pk)
    try:
        payments.decide(pk, True)
    except ValidationError as error:
        return render(
            request,
            "memberships/pending_payments.html",
            {
                "payments": payments.waiting_payments(),
                "error": error.messages[0],
            },
        )
    return redirect("pending_payments")


@require_POST
@admin_required
def payment_reject(request, pk):
    get_object_or_404(Payment, pk=pk)
    try:
        payments.decide(pk, False)
    except ValidationError as error:
        return render(
            request,
            "memberships/pending_payments.html",
            {
                "payments": payments.waiting_payments(),
                "error": error.messages[0],
            },
        )
    return redirect("pending_payments")


@csrf_exempt
@require_POST
def paymob_webhook(request):
    received = request.GET.get("hmac")
    if not received:
        return HttpResponse("Missing signature", status=400)
    try:
        obj = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return HttpResponse("Bad JSON", status=400)
    try:
        payment_type = obj["type"]
    except (KeyError, TypeError):
        return HttpResponse("Missing parts", status=400)
    if payment_type != "TRANSACTION":
        return HttpResponse("OK")
    if "obj" not in obj:
        return HttpResponse("Missing parts", status=400)
    fields = paymob_fields(obj["obj"])
    if not paymob_signature(fields, received):
        return HttpResponse("Wrong signature", status=403)
    from . import paymob
    paymob.handle_result(fields)
    return HttpResponse("OK")


def paymob_fields(obj):
    from . import paymob
    return paymob.fields_from_webhook(obj)


def paymob_signature(fields, received):
    from . import paymob
    return paymob.signature_ok(fields, received)


@require_GET
def payment_return(request):
    from . import paymob
    fields = paymob.fields_from_return(request.GET)
    received = request.GET.get("hmac")
    payment = None
    if received and paymob.signature_ok(fields, received):
        payment = paymob.handle_result(fields)
    url = reverse("my_membership")
    if payment:
        url = f"{url}?payment={payment.pk}"
    return redirect(url)


@role_required(User.Role.MEMBER)
def invoice_detail(request, pk):
    payment = get_object_or_404(
        Payment.objects.select_related(
            "member", "plan", "membership", "promo_code"
        ),
        pk=pk,
        member=request.user,
        status=Payment.Status.PAID,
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
    payments.expire_abandoned()
    data = request.POST if request.method == "POST" else request.GET
    text = data.get("member", "").strip()
    context = {"query": text}

    paid = request.GET.get("paid", "")
    if paid.isdecimal() and len(paid) <= 12:
        context["paid"] = (
            Payment.objects.filter(
                pk=int(paid),
                status=Payment.Status.PAID,
            )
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
                if form_class is PaymentMethodForm:
                    form = form_class(
                        request.POST,
                        methods=payments.DESK_METHODS,
                    )
                else:
                    form = form_class(
                        request.POST,
                        methods=payments.DESK_METHODS,
                        member=member,
                    )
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
                if form_class is PaymentMethodForm:
                    form = form_class(
                        methods=payments.DESK_METHODS,
                    )
                else:
                    form = form_class(
                        methods=payments.DESK_METHODS,
                        member=member,
                        initial={"plan": membership.plan_id} if membership else None,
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
