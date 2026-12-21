from django.urls import path

from . import views

urlpatterns = [
    path("emails/win-back/", views.winback_list, name="winback_list"),
    path("emails/win-back/send/", views.winback_send, name="winback_send"),
    path("emails/log/", views.email_log, name="email_log"),
    path("emails/messages/", views.message_list, name="winback_messages"),
    path("emails/messages/new/", views.message_create, name="winback_message_create"),
    path("emails/messages/<int:pk>/", views.message_edit, name="winback_message_edit"),
]