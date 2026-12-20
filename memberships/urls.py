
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

    path("check-in/", views.check_in, name="check_in"),
    path("desk/feed/", views.desk_feed, name="desk_feed"),
    path("membership/check-in/", views.my_check_in, name="my_check_in"),
    path("membership/check-in/status/", views.my_check_in_status, name="my_check_in_status"),
]
