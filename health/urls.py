from django.urls import path

from . import views

urlpatterns = [
    path("health/", views.home, name="health_home"),
    path("health/results/", views.result_list, name="health_results"),
    path("health/results/<int:pk>/", views.result_detail, name="health_result"),
    path("health/weight/", views.weight_log, name="health_weight"),
    path("health/weight/target/", views.target_save, name="health_target_save"),
    path("health/weight/<int:pk>/delete/", views.weight_delete, name="health_weight_delete"),
    path("health/members/<int:member_id>/", views.member_health, name="health_member"),
]
