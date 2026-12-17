from django.test import TestCase
from django.urls import reverse

from accounts.models import User

from .models import Message, TrainerAssignment

PASSWORD = "test-pass-12345"


class MessagingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = User.objects.create_user(
            email="mona@nabd.test", password=PASSWORD, role=User.Role.MEMBER, first_name="Mona"
        )
        cls.other_member = User.objects.create_user(
            email="omar@nabd.test", password=PASSWORD, role=User.Role.MEMBER
        )
        cls.trainer = User.objects.create_user(
            email="coach@nabd.test", password=PASSWORD, role=User.Role.TRAINER, first_name="Karim"
        )
        cls.other_trainer = User.objects.create_user(
            email="other.coach@nabd.test", password=PASSWORD, role=User.Role.TRAINER
        )
        cls.assignment = TrainerAssignment.objects.create(member=cls.member, trainer=cls.trainer)

    def chat_url(self):
        return reverse("member_messages", args=[self.member.pk])

    def send_as_member(self, body):
        self.client.force_login(self.member)
        return self.client.post(reverse("my_messages"), {"body": body})

    def send_as_trainer(self, body):
        self.client.force_login(self.trainer)
        return self.client.post(self.chat_url(), {"body": body})

    def test_member_messages_their_trainer(self):
        response = self.send_as_member("  Can we move leg day?  ")
        self.assertRedirects(response, reverse("my_messages"))
        message = Message.objects.get()
        self.assertEqual(
            (message.member, message.trainer, message.sender, message.body),
            (self.member, self.trainer, self.member, "Can we move leg day?"),
        )

    def test_trainer_replies_and_both_see_the_conversation(self):
        self.send_as_member("Can we move leg day?")
        self.assertRedirects(self.send_as_trainer("Sure, Thursday works."), self.chat_url())

        self.assertContains(self.client.get(self.chat_url()), "Can we move leg day?")
        self.client.force_login(self.member)
        response = self.client.get(reverse("my_messages"))
        self.assertContains(response, "Sure, Thursday works.")
        self.assertEqual(len(response.context["chat"]), 2)

    def test_another_trainer_cannot_read_or_send(self):
        self.send_as_member("Private question")
        self.client.force_login(self.other_trainer)
        self.assertEqual(self.client.get(self.chat_url()).status_code, 404)
        self.assertEqual(self.client.post(self.chat_url(), {"body": "Hi"}).status_code, 404)
        self.assertEqual(Message.objects.count(), 1)

    def test_another_member_cannot_see_the_messages(self):
        self.send_as_member("Private question")
        self.client.force_login(self.other_member)
        response = self.client.get(reverse("my_messages"))
        self.assertNotContains(response, "Private question")
        self.assertIsNone(response.context["other"])
        self.assertEqual(self.client.get(self.chat_url()).status_code, 403)

    def test_old_trainer_loses_access_after_reassignment(self):
        self.send_as_member("Before the change")
        self.assignment.trainer = self.other_trainer
        self.assignment.save()

        self.client.force_login(self.trainer)
        self.assertEqual(self.client.get(self.chat_url()).status_code, 404)
        self.client.force_login(self.member)
        self.assertNotContains(self.client.get(reverse("my_messages")), "Before the change")

    def test_member_without_trainer_sees_a_note_and_cannot_send(self):
        self.client.force_login(self.other_member)
        response = self.client.post(reverse("my_messages"), {"body": "Hello?"})
        self.assertContains(response, "You don't have a trainer yet.")
        self.assertFalse(Message.objects.exists())

    def test_empty_message_is_rejected(self):
        response = self.send_as_member("   ")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Message.objects.exists())

    def test_unread_count_and_reading(self):
        self.send_as_member("One")
        self.send_as_member("Two")
        self.client.force_login(self.trainer)
        members = self.client.get(reverse("my_members")).context["assignments"]
        self.assertEqual(members[0].unread, 2)

        self.client.get(self.chat_url())
        self.assertFalse(Message.objects.filter(read_at__isnull=True).exists())
        members = self.client.get(reverse("my_members")).context["assignments"]
        self.assertEqual(members[0].unread, 0)

    def test_only_members_and_trainers_use_their_pages(self):
        self.client.force_login(self.trainer)
        self.assertEqual(self.client.get(reverse("my_messages")).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("my_messages")).status_code, 302)
        self.assertEqual(self.client.get(self.chat_url()).status_code, 302)
