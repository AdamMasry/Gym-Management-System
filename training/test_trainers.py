"""Trainer profiles and assigning trainers to members (#16)."""
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from accounts.models import User

from .forms import AssignTrainerForm
from .models import TrainerAssignment, TrainerProfile


PASSWORD = "Test-Pass-12345"


class TrainerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        def user(email, role, first, last="Adel", **extra):
            return User.objects.create_user(
                email=email, password=PASSWORD, role=role, first_name=first, last_name=last, **extra,
            )

        cls.admin = user("admin@nabd.test", User.Role.ADMIN, "Salma")
        cls.youssef = user("youssef@nabd.test", User.Role.TRAINER, "Youssef")
        cls.hana = user("hana@nabd.test", User.Role.TRAINER, "Hana", "Fawzy")
        cls.mona = user("mona@nabd.test", User.Role.MEMBER, "Mona", "Saleh")
        cls.omar = user("omar@nabd.test", User.Role.MEMBER, "Omar", "Khaled")
        cls.youssef_profile = TrainerProfile.objects.create(
            user=cls.youssef, specialty="Strength", bio="Ten years of powerlifting.",
        )

    # Profiles

    def test_trainer_creates_their_profile(self):
        self.client.force_login(self.hana)
        response = self.client.get(reverse("edit_my_profile"))
        self.assertTrue(response.context["is_new"])
        response = self.client.post(reverse("edit_my_profile"), {"specialty": "Yoga", "bio": "Morning flow."})
        profile = TrainerProfile.objects.get(user=self.hana)
        self.assertRedirects(response, reverse("trainer_detail", args=[profile.pk]))
        self.assertEqual(profile.specialty, "Yoga")

    def test_trainer_edits_their_profile_without_making_a_second_one(self):
        self.client.force_login(self.youssef)
        response = self.client.get(reverse("edit_my_profile"))
        self.assertFalse(response.context["is_new"])
        self.client.post(reverse("edit_my_profile"), {"specialty": "Strength and mobility", "bio": ""})
        self.assertEqual(TrainerProfile.objects.filter(user=self.youssef).count(), 1)
        self.youssef_profile.refresh_from_db()
        self.assertEqual(self.youssef_profile.specialty, "Strength and mobility")
        self.assertEqual(self.youssef_profile.bio, "")

    def test_specialty_is_required(self):
        self.client.force_login(self.hana)
        response = self.client.post(reverse("edit_my_profile"), {"specialty": "", "bio": "x"})
        self.assertIn("specialty", response.context["form"].errors)
        self.assertFalse(TrainerProfile.objects.filter(user=self.hana).exists())

    def test_profile_post_cannot_change_whose_profile_it_is(self):
        self.client.force_login(self.hana)
        self.client.post(reverse("edit_my_profile"), {"specialty": "Yoga", "user": self.youssef.pk})
        self.assertEqual(TrainerProfile.objects.get(specialty="Yoga").user, self.hana)
        self.youssef_profile.refresh_from_db()
        self.assertEqual(self.youssef_profile.specialty, "Strength")

    def test_everyone_logged_in_sees_trainer_profiles(self):
        self.client.force_login(self.mona)
        response = self.client.get(reverse("trainer_list"))
        self.assertContains(response, "Youssef Adel")
        self.assertContains(response, "Strength")
        response = self.client.get(reverse("trainer_detail", args=[self.youssef_profile.pk]))
        self.assertContains(response, "Ten years of powerlifting.")
        self.assertNotContains(response, reverse("edit_my_profile"))

    def test_profile_without_bio_shows_a_note(self):
        profile = TrainerProfile.objects.create(user=self.hana, specialty="Yoga")
        self.client.force_login(self.mona)
        response = self.client.get(reverse("trainer_detail", args=[profile.pk]))
        self.assertContains(response, "hasn't written a bio yet")

    def test_trainer_sees_edit_link_on_own_profile(self):
        self.client.force_login(self.youssef)
        response = self.client.get(reverse("trainer_detail", args=[self.youssef_profile.pk]))
        self.assertContains(response, reverse("edit_my_profile"))

    def test_deactivated_trainer_is_hidden(self):
        self.youssef.is_active = False
        self.youssef.save()
        self.client.force_login(self.mona)
        self.assertNotContains(self.client.get(reverse("trainer_list")), "Youssef")
        response = self.client.get(reverse("trainer_detail", args=[self.youssef_profile.pk]))
        self.assertEqual(response.status_code, 404)

    def test_user_who_is_no_longer_a_trainer_is_hidden(self):
        self.youssef.role = User.Role.MEMBER
        self.youssef.save()
        self.client.force_login(self.mona)
        self.assertNotContains(self.client.get(reverse("trainer_list")), "Youssef")
        response = self.client.get(reverse("trainer_detail", args=[self.youssef_profile.pk]))
        self.assertEqual(response.status_code, 404)

    def test_only_trainers_edit_a_profile(self):
        self.client.force_login(self.mona)
        self.assertEqual(self.client.get(reverse("edit_my_profile")).status_code, 403)

    # Assignment

    def test_admin_assigns_a_trainer(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse("assign_trainer"), {"member": self.mona.pk, "trainer": self.youssef.pk})
        self.assertRedirects(response, reverse("assign_trainer"))
        self.assertEqual(TrainerAssignment.objects.get(member=self.mona).trainer, self.youssef)

    def test_assigning_again_moves_the_member_to_the_new_trainer(self):
        TrainerAssignment.objects.create(member=self.mona, trainer=self.youssef)
        self.client.force_login(self.admin)
        self.client.post(reverse("assign_trainer"), {"member": self.mona.pk, "trainer": self.hana.pk})
        self.assertEqual(TrainerAssignment.objects.filter(member=self.mona).count(), 1)
        self.assertEqual(TrainerAssignment.objects.get(member=self.mona).trainer, self.hana)

    def test_admin_removes_an_assignment(self):
        assignment = TrainerAssignment.objects.create(member=self.mona, trainer=self.youssef)
        self.client.force_login(self.admin)
        response = self.client.post(reverse("unassign_trainer", args=[assignment.pk]))
        self.assertRedirects(response, reverse("assign_trainer"))
        self.assertFalse(TrainerAssignment.objects.exists())

    def test_assign_page_lists_assignments(self):
        TrainerAssignment.objects.create(member=self.mona, trainer=self.youssef)
        self.client.force_login(self.admin)
        response = self.client.get(reverse("assign_trainer"))
        self.assertEqual(list(response.context["assignments"]), list(TrainerAssignment.objects.all()))
        self.assertContains(response, "Mona Saleh")

    def test_form_refuses_wrong_roles_and_inactive_users(self):
        form = AssignTrainerForm(data={"member": self.youssef.pk, "trainer": self.mona.pk})
        self.assertFalse(form.is_valid())
        self.assertIn("member", form.errors)
        self.assertIn("trainer", form.errors)

        self.hana.is_active = False
        self.hana.save()
        form = AssignTrainerForm(data={"member": self.mona.pk, "trainer": self.hana.pk})
        self.assertFalse(form.is_valid())
        self.assertIn("trainer", form.errors)

    def test_bad_assignment_post_saves_nothing(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse("assign_trainer"), {"member": self.youssef.pk, "trainer": self.hana.pk})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(TrainerAssignment.objects.exists())

    def test_model_checks_roles(self):
        with self.assertRaises(ValidationError):
            TrainerAssignment(member=self.mona, trainer=self.omar).full_clean()
        with self.assertRaises(ValidationError):
            TrainerAssignment(member=self.youssef, trainer=self.hana).full_clean()

    def test_unassign_needs_post_and_admin(self):
        assignment = TrainerAssignment.objects.create(member=self.mona, trainer=self.youssef)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("unassign_trainer", args=[assignment.pk])).status_code, 405)
        self.client.force_login(self.youssef)
        self.assertEqual(self.client.post(reverse("unassign_trainer", args=[assignment.pk])).status_code, 403)
        self.assertTrue(TrainerAssignment.objects.exists())

    # My members

    def test_trainer_sees_only_their_active_members(self):
        TrainerAssignment.objects.create(member=self.mona, trainer=self.youssef)
        TrainerAssignment.objects.create(member=self.omar, trainer=self.hana)
        gone = User.objects.create_user(
            email="gone@nabd.test", password=PASSWORD, role=User.Role.MEMBER, is_active=False,
        )
        TrainerAssignment.objects.create(member=gone, trainer=self.youssef)
        self.client.force_login(self.youssef)
        response = self.client.get(reverse("my_members"))
        self.assertEqual([a.member for a in response.context["assignments"]], [self.mona])
        self.assertNotContains(response, "Omar")

    def test_removing_a_trainer_removes_their_assignments(self):
        TrainerAssignment.objects.create(member=self.mona, trainer=self.hana)
        self.hana.delete()
        self.assertFalse(TrainerAssignment.objects.exists())