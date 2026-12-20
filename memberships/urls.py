
from django.urls import path

from . import views

urlpatterns = [
    path("plans/", views.plan_list, name="plan_list"),
    path("plans/new/", views.plan_create, name="plan_create"),
    path("plans/<int:pk>/edit/", views.plan_edit, name="plan_edit"),
    path("plans/<int:pk>/delete/", views.plan_delete, name="plan_delete"),
    path("promo-codes/", views.promo_code_list, name="promo_code_list"),
    path("promo-codes/new/", views.promo_code_create, name="promo_code_create"),
    path("promo-codes/<int:pk>/edit/", views.promo_code_edit, name="promo_code_edit"),

    path("membership/", views.my_membership, name="my_membership"),
    path("membership/subscribe/", views.subscribe, name="subscribe"),
    path("membership/renew/", views.renew_membership, name="renew_membership"),
    path("membership/freeze/", views.freeze_membership, name="freeze_membership"),

    path("memberships/", views.membership_list, name="membership_list"),

    path("payments/", views.payment_history, name="payment_history"),
    path("payments/record/", views.record_payment, name="record_payment"),
    path("payments/<int:pk>/invoice/", views.invoice_detail, name="invoice_detail"),
    path("payments/<int:pk>/upload/", views.payment_upload, name="payment_upload"),
    path("payments/<int:pk>/cancel/", views.payment_cancel, name="payment_cancel"),
    path("payments/<int:pk>/screenshot/", views.payment_screenshot, name="payment_screenshot"),
    path("payments/pending/", views.pending_payments, name="pending_payments"),
    path("payments/<int:pk>/approve/", views.payment_approve, name="payment_approve"),
    path("payments/<int:pk>/reject/", views.payment_reject, name="payment_reject"),
    path("payments/online/webhook/", views.paymob_webhook, name="paymob_webhook"),
    path("payments/online/return/", views.payment_return, name="payment_return"),

    path("check-in/", views.check_in, name="check_in"),
    path("desk/feed/", views.desk_feed, name="desk_feed"),
    path("membership/check-in/", views.my_check_in, name="my_check_in"),
    path("membership/check-in/status/", views.my_check_in_status, name="my_check_in_status"),
]
