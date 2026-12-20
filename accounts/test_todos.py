from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import TodoItem, User


class TodoItemTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.trainer = User.objects.create_user(
            email="todo-trainer@nabd.test",
            password="test-pass-12345",
            role=User.Role.TRAINER,
        )
        cls.admin = User.objects.create_user(
            email="todo-admin@nabd.test",
            password="test-pass-12345",
            role=User.Role.ADMIN,
        )
        cls.member = User.objects.create_user(
            email="todo-member@nabd.test",
            password="test-pass-12345",
            role=User.Role.MEMBER,
        )
        cls.receptionist = User.objects.create_user(
            email="todo-desk@nabd.test",
            password="test-pass-12345",
            role=User.Role.RECEPTIONIST,
        )

    def test_owner_can_add_edit_tick_and_delete(self):
        self.client.force_login(self.trainer)
        today = timezone.localdate()
        response = self.client.post(
            reverse("todo_add"),
            {"title": "Call member", "date": today.isoformat()},
        )
        self.assertEqual(response.status_code, 302)
        item = TodoItem.objects.get(owner=self.trainer)
        self.assertEqual(item.owner, self.trainer)

        self.assertEqual(
            self.client.post(
                reverse("todo_edit", args=[item.pk]),
                {"title": "Updated", "date": today.isoformat()},
            ).status_code,
            302,
        )
        item.refresh_from_db()
        self.assertEqual(item.title, "Updated")

        self.assertEqual(
            self.client.post(reverse("todo_tick", args=[item.pk])).status_code,
            302,
        )
        item.refresh_from_db()
        self.assertTrue(item.is_done)

        self.assertEqual(
            self.client.post(reverse("todo_delete", args=[item.pk])).status_code,
            302,
        )
        self.assertFalse(TodoItem.objects.filter(pk=item.pk).exists())

    def test_other_owner_cannot_edit_tick_or_delete(self):
        item = TodoItem.objects.create(
            owner=self.trainer,
            title="Private",
            date=timezone.localdate(),
        )
        self.client.force_login(self.admin)
        for name in ("todo_edit", "todo_tick", "todo_delete"):
            with self.subTest(name=name):
                response = (
                    self.client.get(reverse(name, args=[item.pk]))
                    if name == "todo_edit"
                    else self.client.post(reverse(name, args=[item.pk]))
                )
                self.assertEqual(response.status_code, 404)
        item.refresh_from_db()
        self.assertEqual(item.owner, self.trainer)
        self.assertFalse(item.is_done)
