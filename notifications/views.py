from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.permissions import admin_required
from memberships.models import PromoCode

from . import winback
from .forms import WinbackMessageForm
from .models import EmailLog, WinbackMessage


@admin_required
def winback_list(request):
    today = timezone.localdate()
    found = winback.candidates(today)
    quiet = [c for c in found if c.kind == EmailLog.Kind.MOTIVATIONAL]
    ended = [c for c in found if c.kind == EmailLog.Kind.RENEWAL]
    month_start = today.replace(day=1)
    codes = PromoCode.objects.filter(source=PromoCode.Source.WINBACK, created_at__date__gte=month_start)
    return render(
        request,
        "notifications/winback_list.html",
        {
            "quiet": quiet,
            "ended": ended,
            "ready_count": sum(1 for c in found if c.ready),
            "quiet_ready": sum(1 for c in quiet if c.ready),
            "ended_ready": sum(1 for c in ended if c.ready),
            "codes_this_month": codes.count(),
            "codes_used": codes.filter(used_count__gt=0).count(),
            "sent": request.GET.get("sent"),
        },
    )


@require_POST
@admin_required
def winback_send(request):
    """Send now: one member (member and kind posted) or everyone who is ready."""
    member_id = request.POST.get("member", "")
    kind = request.POST.get("kind", "")
    sent = 0
    for candidate in winback.candidates():
        if member_id and (str(candidate.member.pk) != member_id or candidate.kind != kind):
            continue
        log = winback.send(candidate)
        if log and log.status == EmailLog.Status.SENT:
            sent += 1
    return redirect(f"{reverse('winback_list')}?sent={sent}")


@admin_required
def email_log(request):
    logs = EmailLog.objects.select_related("member")
    kind = request.GET.get("type", "")
    if kind == "FAILED":
        logs = logs.filter(status=EmailLog.Status.FAILED)
    elif kind in EmailLog.Kind.values:
        logs = logs.filter(kind=kind)
    page = Paginator(logs, 50).get_page(request.GET.get("page"))
    return render(
        request,
        "notifications/email_log.html",
        {
            "page": page,
            "kind": kind,
            "kinds": EmailLog.Kind.choices,
            "failed_count": EmailLog.objects.filter(status=EmailLog.Status.FAILED).count(),
        },
    )


def message_page(request, message):
    form = WinbackMessageForm(request.POST or None, instance=message)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        return redirect("winback_message_edit", pk=saved.pk)
    return render(
        request,
        "notifications/messages.html",
        {
            "messages_list": WinbackMessage.objects.all(),
            "form": form,
            "current": message,
            "placeholders": ["{first_name}", "{days_quiet}", "{plan}", "{ended_on}", "{code}", "{code_expires}"],
        },
    )


@admin_required
def message_list(request):
    first = WinbackMessage.objects.first()
    if first:
        return redirect("winback_message_edit", pk=first.pk)
    return redirect("winback_message_create")


@admin_required
def message_create(request):
    return message_page(request, WinbackMessage())


@admin_required
def message_edit(request, pk):
    return message_page(request, get_object_or_404(WinbackMessage, pk=pk))