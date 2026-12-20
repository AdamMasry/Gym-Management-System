from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from accounts.models import User
from memberships.models import MembershipPlan, Payment, TransferScreenshot


PASSWORD = "Test-Pass-12345"


class TransferTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = User.objects.create_user(
            email="transfer@nabd.test",
            password=PASSWORD,
            role=User.Role.MEMBER,
        )
        cls.other = User.objects.create_user(
            email="other-transfer@nabd.test",
            password=PASSWORD,
            role=User.Role.MEMBER,
        )
        cls.admin = User.objects.create_user(
            email="transfer-admin@nabd.test",
            password=PASSWORD,
            role=User.Role.ADMIN,
        )
        cls.plan = MembershipPlan.objects.create(
            name="Transfer Plan",
            duration_days=30,
            price="500.00",
        )

    def image_file(self, image_format="PNG", size=(20, 20)):
        output = BytesIO()
        Image.new("RGB", size, "white").save(output, format=image_format)
        name = "transfer.png" if image_format == "PNG" else "transfer.jpg"
        return SimpleUploadedFile(
            name,
            output.getvalue(),
            content_type="image/png"
            if image_format == "PNG"
            else "image/jpeg",
        )

    @override_settings(INSTAPAY_NUMBER="123456", EWALLET_NUMBER="")
    def test_instapay_and_hidden_ewallet_methods(self):
        self.client.force_login(self.member)
        response = self.client.get(reverse("subscribe"))
        self.assertContains(response, "Instapay")
        self.assertNotContains(response, "E-Wallet")

    def test_owner_admin_and_other_member_screenshot_access(self):
        payment = Payment.objects.create(
            member=self.member,
            plan=self.plan,
            amount=self.plan.price,
            status=Payment.Status.PENDING,
            payment_method=Payment.PaymentMethod.INSTAPAY,
        )
        shot = TransferScreenshot.objects.create(
            payment=payment,
            image=b"png",
            content_type="image/png",
        )

        self.client.force_login(self.member)
        response = self.client.get(
            reverse("payment_screenshot", args=[payment.pk])
        )
        self.assertEqual(response.status_code, 200)

        self.client.force_login(self.admin)
        response = self.client.get(
            reverse("payment_screenshot", args=[payment.pk])
        )
        self.assertEqual(response.status_code, 200)

        self.client.force_login(self.other)
        response = self.client.get(
            reverse("payment_screenshot", args=[payment.pk])
        )
        self.assertEqual(response.status_code, 404)
