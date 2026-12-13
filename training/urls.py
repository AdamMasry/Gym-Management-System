from django.urls import path

from . import views

urlpatterns = [
    path("trainers/", views.trainer_list, name="trainer_list"),
    path("trainers/<int:pk>/", views.trainer_detail, name="trainer_detail"),
    path("trainers/me/edit/", views.edit_my_profile, name="edit_my_profile"),
    path("trainers/me/members/", views.my_members, name="my_members"),
    path("trainers/assign/", views.assign_trainer, name="assign_trainer"),
    path("trainers/assign/<int:pk>/remove/", views.unassign_trainer, name="unassign_trainer"),
    path("classes/", views.class_schedule, name="class_schedule"),
    path("classes/new/", views.class_create, name="class_create"),
    path("classes/<int:pk>/edit/", views.class_edit, name="class_edit"),
    path("workouts/me/", views.my_workout_plan, name="my_workout_plan"),
    path("workouts/members/<int:member_id>/", views.member_workout_plans, name="member_workout_plans"),
    path("workouts/members/<int:member_id>/new/", views.workout_plan_create, name="workout_plan_create"),
    path("workouts/<int:pk>/edit/", views.workout_plan_edit, name="workout_plan_edit"),
    path("workouts/<int:pk>/delete/", views.workout_plan_delete, name="workout_plan_delete"),
    path("classes/<int:pk>/book/", views.book_class, name="book_class"),
    path("my-bookings/", views.my_bookings, name="my_bookings"),
    path("bookings/<int:pk>/cancel/", views.cancel_booking, name="cancel_booking"),
    path("progress/", views.my_progress, name="my_progress"),
    path("progress/weight/<int:pk>/delete/", views.weight_log_delete, name="weight_log_delete"),
    path("progress/lifts/<int:pk>/delete/", views.lift_log_delete, name="lift_log_delete"),
    path("exercises/", views.exercise_list, name="exercise_list"),
    path("exercises/search/", views.exercise_search, name="exercise_search"),
    path("exercises/new/", views.exercise_create, name="exercise_create"),
    path("exercises/visibility/", views.exercise_visibility, name="exercise_visibility"),
    path("exercises/old-names/", views.old_lift_names, name="old_lift_names"),
    path("exercises/<int:pk>/", views.exercise_detail, name="exercise_detail"),
    path("exercises/<int:pk>/edit/", views.exercise_edit, name="exercise_edit"),
]
