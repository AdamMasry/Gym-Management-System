"""Instapay and E-Wallet transfers, and card payments through Paymob (#41)."""
import hashlib
import hmac
import json
from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from accounts.models import User
from memberships import payments, paymob
from memberships.models import Membership, MembershipPlan, Payment, PromoCode, TransferScreenshot


PASSWORD = "Test-Pass-12345"
PAYMOB = dict(
    PAYMOB_SECRET_KEY="egy_sk_test_fake",
    PAYMOB_PUBLIC_KEY="egy_pk_test_fake",
    PAYMOB_HMAC_SECRET="paymob-hmac-fake",
    PAYMOB_INTEGRATION_ID="123456",
)


def png(size=(20, 20), image_format="PNG"):
    output = BytesIO()
    Image.new("RGB", size, "white").save(output, format=image_format)
    name = "shot.png" if image_format == "PNG" else "shot.jpg"
    return SimpleUploadedFile(name, output.getvalue(), content_type="image/png")


@override_settings(INSTAPAY_NUMBER="01001234567", EWALLET_NUMBER="01107654321")
class TransferTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = User.objects.create_user(
            email="mona@nabd.test", password=PASSWORD, role=User.Role.MEMBER,
            first_name="Mona", phone="01000000000",
        )
        cls.admin = User.objects.create_user(
            email="admin@nabd.test", password=PASSWORD, role=User.Role.ADMIN,
        )
        cls.plan = MembershipPlan.objects.create(
            name="Monthly", duration_days=30, price=Decimal("600.00"),
        )

    def setUp(self):
        self.client.force_login(self.member)

    def subscribe(self, method="INSTAPAY", promo_code=""):
        return self.client.post(reverse("subscribe"), {
            "plan": self.plan.pk, "payment_method": method, "promo_code": promo_code,
        })

    def upload(self, payment, file=None):
        return self.client.post(
            reverse("payment_upload", args=[payment.pk]), {"image": file or png()},
        )

    def test_instapay_subscribe_waits_and_starts_no_membership(self):
        response = self.subscribe()
        self.assertRedirects(response, reverse("my_membership"))
        payment = Payment.objects.get()
        self.assertEqual(payment.status, Payment.Status.PENDING)
        self.assertEqual(payment.payment_method, Payment.PaymentMethod.INSTAPAY)
        self.assertFalse(Membership.objects.exists())
        response = self.client.get(reverse("my_membership"))
        self.assertContains(response, "Pay with Instapay")
        self.assertContains(response, "01001234567")

    def test_ewallet_shows_the_ewallet_number(self):
        self.subscribe(method="EWALLET")
        response = self.client.get(reverse("my_membership"))
        self.assertContains(response, "Pay with E-Wallet")
        self.assertContains(response, "01107654321")

    def test_upload_screenshot_then_admin_approves(self):
        self.subscribe()
        payment = Payment.objects.get()
        self.upload(payment)
        shot = TransferScreenshot.objects.get(payment=payment)
        self.assertEqual(shot.content_type, "image/png")
        self.assertTrue(payments.is_waiting(payment))
        self.assertContains(self.client.get(reverse("my_membership")), "Waiting for Approval")

        self.client.force_login(self.admin)
        response = self.client.get(reverse("pending_payments"))
        self.assertIn(payment, list(response.context["payments"]))
        self.client.post(reverse("payment_approve", args=[payment.pk]))
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.PAID)
        membership = Membership.objects.get(member=self.member)
        self.assertEqual(payment.membership, membership)
        self.assertEqual(membership.end_date, timezone.localdate() + timedelta(days=30))

    def test_admin_rejects_and_the_promo_code_comes_back(self):
        promo = PromoCode.objects.create(
            code="TEN", discount_type="PERCENTAGE", discount_value=Decimal("10"),
            expiry_date=timezone.localdate() + timedelta(days=5), max_uses=1,
        )
        self.subscribe(promo_code="TEN")
        payment = Payment.objects.get()
        self.assertEqual(payment.amount, Decimal("540.00"))
        promo.refresh_from_db()
        self.assertEqual(promo.used_count, 1)
        self.upload(payment)

        self.client.force_login(self.admin)
        self.client.post(reverse("payment_reject", args=[payment.pk]))
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.FAILED)
        promo.refresh_from_db()
        self.assertEqual(promo.used_count, 0)
        self.assertFalse(Membership.objects.exists())

        self.client.force_login(self.member)
        response = self.client.get(reverse("my_membership"))
        self.assertTrue(response.context["transfer_failed"])

    def test_admin_cannot_approve_a_transfer_without_a_screenshot(self):
        self.subscribe()
        payment = Payment.objects.get()
        self.client.force_login(self.admin)
        self.client.post(reverse("payment_approve", args=[payment.pk]))
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.PENDING)

    def test_second_screenshot_is_ignored(self):
        self.subscribe()
        payment = Payment.objects.get()
        self.upload(payment)
        self.upload(payment, png(size=(40, 40), image_format="JPEG"))
        self.assertEqual(TransferScreenshot.objects.filter(payment=payment).count(), 1)
        self.assertEqual(TransferScreenshot.objects.get().content_type, "image/png")

    def test_bad_file_is_refused(self):
        self.subscribe()
        payment = Payment.objects.get()
        bad = SimpleUploadedFile("shot.png", b"not an image", content_type="image/png")
        response = self.upload(payment, bad)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["screenshot_error"])
        self.assertFalse(TransferScreenshot.objects.exists())

    def test_gif_is_refused(self):
        self.subscribe()
        payment = Payment.objects.get()
        output = BytesIO()
        Image.new("RGB", (10, 10)).save(output, format="GIF")
        gif = SimpleUploadedFile("shot.gif", output.getvalue(), content_type="image/gif")
        self.upload(payment, gif)
        self.assertFalse(TransferScreenshot.objects.exists())

    def test_upload_on_a_cash_payment_is_ignored(self):
        self.subscribe(method="CASH")
        payment = Payment.objects.get()
        self.upload(payment)
        self.assertFalse(TransferScreenshot.objects.exists())

    def test_member_cancels_before_sending(self):
        self.subscribe()
        payment = Payment.objects.get()
        self.client.post(reverse("payment_cancel", args=[payment.pk]))
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.FAILED)

    def test_member_cannot_cancel_while_waiting_for_approval(self):
        self.subscribe()
        payment = Payment.objects.get()
        self.upload(payment)
        self.client.post(reverse("payment_cancel", args=[payment.pk]))
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.PENDING)

    def test_new_payment_closes_an_unsent_transfer(self):
        self.subscribe()
        first = Payment.objects.get()
        self.subscribe(method="EWALLET")
        first.refresh_from_db()
        self.assertEqual(first.status, Payment.Status.FAILED)
        self.assertEqual(Payment.objects.filter(status=Payment.Status.PENDING).count(), 1)

    def test_no_new_payment_while_one_waits_for_approval(self):
        self.subscribe()
        payment = Payment.objects.get()
        self.upload(payment)
        response = self.subscribe(method="CASH")
        self.assertContains(response, "already waiting for approval")
        self.assertEqual(Payment.objects.count(), 1)

    def test_unsent_transfers_expire_after_24_hours(self):
        self.subscribe()
        old = Payment.objects.get()
        Payment.objects.filter(pk=old.pk).update(payment_date=timezone.now() - timedelta(hours=25))
        self.assertEqual(payments.expire_abandoned(), 1)
        old.refresh_from_db()
        self.assertEqual(old.status, Payment.Status.FAILED)

    def test_sent_transfers_do_not_expire(self):
        self.subscribe()
        payment = Payment.objects.get()
        self.upload(payment)
        Payment.objects.filter(pk=payment.pk).update(payment_date=timezone.now() - timedelta(days=3))
        self.assertEqual(payments.expire_abandoned(), 0)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.PENDING)

    def test_expire_command(self):
        from django.core.management import call_command
        from io import StringIO
        self.subscribe()
        Payment.objects.update(payment_date=timezone.now() - timedelta(hours=30))
        call_command("expire_payments", stdout=StringIO())
        self.assertEqual(Payment.objects.get().status, Payment.Status.FAILED)

    def test_renewing_by_instapay_extends_only_after_approval(self):
        today = timezone.localdate()
        membership = Membership.objects.create(
            member=self.member, plan=self.plan,
            start_date=today - timedelta(days=5), end_date=today + timedelta(days=25),
        )
        self.client.post(reverse("renew_membership"), {"payment_method": "INSTAPAY"})
        payment = Payment.objects.get()
        membership.refresh_from_db()
        self.assertEqual(membership.end_date, today + timedelta(days=25))
        self.upload(payment)
        payments.decide(payment.pk, True)
        membership.refresh_from_db()
        self.assertEqual(membership.end_date, today + timedelta(days=55))

    @override_settings(INSTAPAY_NUMBER="", EWALLET_NUMBER="<set me>")
    def test_methods_without_a_number_are_hidden(self):
        self.assertNotIn(Payment.PaymentMethod.INSTAPAY, payments.member_methods())
        self.assertNotIn(Payment.PaymentMethod.EWALLET, payments.member_methods())


def signed(fields):
    text = "".join(paymob._signature_value(fields, key) for key in paymob.SIGNATURE_KEYS)
    return hmac.new(b"paymob-hmac-fake", text.encode(), hashlib.sha512).hexdigest()


@override_settings(**PAYMOB)
class PaymobFlowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = User.objects.create_user(
            email="card@nabd.test", password=PASSWORD, role=User.Role.MEMBER,
            first_name="Seif", last_name="Amr", phone="01000000000",
        )
        cls.no_phone = User.objects.create_user(
            email="nophone@nabd.test", password=PASSWORD, role=User.Role.MEMBER,
        )
        cls.plan = MembershipPlan.objects.create(
            name="Monthly", duration_days=30, price=Decimal("600.00"),
        )

    def online_payment(self, order_id="555"):
        payment = payments.create_payment(self.member, self.plan, Payment.PaymentMethod.ONLINE)
        payment.provider_reference = order_id
        payment.save()
        return payment

    def webhook_obj(self, order_id="555", **changes):
        obj = {
            "id": 9001, "amount_cents": 60000, "created_at": "2026-12-21T10:00:00",
            "currency": "EGP", "error_occured": False, "has_parent_transaction": False,
            "integration_id": 123456, "is_3d_secure": True, "is_auth": False,
            "is_capture": False, "is_refunded": False, "is_standalone_payment": True,
            "is_voided": False, "order": {"id": int(order_id)}, "owner": 1,
            "pending": False, "source_data": {"pan": "2346", "sub_type": "MasterCard", "type": "card"},
            "success": True,
        }
        obj.update(changes)
        return obj

    def post_webhook(self, obj, signature=None):
        fields = paymob.fields_from_webhook(obj)
        signature = signature or signed(fields)
        return self.client.post(
            reverse("paymob_webhook") + f"?hmac={signature}",
            data=json.dumps({"type": "TRANSACTION", "obj": obj}),
            content_type="application/json",
        )

    def test_card_option_appears_only_with_test_keys(self):
        self.assertIn(Payment.PaymentMethod.ONLINE, payments.member_methods())
        with self.settings(PAYMOB_PUBLIC_KEY=""):
            self.assertNotIn(Payment.PaymentMethod.ONLINE, payments.member_methods())
        with self.settings(PAYMOB_INTEGRATION_ID="abc"):
            self.assertFalse(paymob.is_ready())

    def test_checkout_sends_the_right_amount_and_saves_the_order(self):
        payment = payments.create_payment(self.member, self.plan, Payment.PaymentMethod.ONLINE)
        with mock.patch.object(paymob, "send_request", return_value={
            "intention_order_id": 777, "client_secret": "secret-abc",
        }) as sent:
            url = paymob.create_checkout(payment, "https://nabd.test/hook", "https://nabd.test/back")
        body = sent.call_args.args[0]
        self.assertEqual(body["amount"], 60000)
        self.assertEqual(body["currency"], "EGP")
        self.assertEqual(body["payment_methods"], [123456])
        self.assertEqual(body["special_reference"], payment.invoice_number)
        self.assertEqual(body["notification_url"], "https://nabd.test/hook")
        self.assertEqual(body["billing_data"]["phone_number"], "01000000000")
        payment.refresh_from_db()
        self.assertEqual(payment.provider_reference, "777")
        self.assertIn("clientSecret=secret-abc", url)
        self.assertIn("publicKey=egy_pk_test_fake", url)

    def test_no_webhook_url_when_not_https(self):
        payment = payments.create_payment(self.member, self.plan, Payment.PaymentMethod.ONLINE)
        with mock.patch.object(paymob, "send_request", return_value={
            "intention_order_id": 1, "client_secret": "s",
        }) as sent:
            paymob.create_checkout(payment, "http://localhost/hook", "http://localhost/back")
        self.assertNotIn("notification_url", sent.call_args.args[0])

    def test_bad_paymob_answer_raises(self):
        payment = payments.create_payment(self.member, self.plan, Payment.PaymentMethod.ONLINE)
        with mock.patch.object(paymob, "send_request", return_value={"detail": "bad"}):
            with self.assertRaises(paymob.PaymobError):
                paymob.create_checkout(payment, "https://a", "https://b")

    def test_subscribe_by_card_goes_to_paymob(self):
        self.client.force_login(self.member)
        with mock.patch.object(paymob, "create_checkout", return_value="https://accept.paymob.com/unifiedcheckout/?x=1"):
            response = self.client.post(reverse("subscribe"), {"plan": self.plan.pk, "payment_method": "ONLINE"})
        self.assertRedirects(response, "https://accept.paymob.com/unifiedcheckout/?x=1", fetch_redirect_response=False)
        self.assertEqual(Payment.objects.get().status, Payment.Status.PENDING)

    def test_paymob_down_fails_the_payment_with_a_message(self):
        self.client.force_login(self.member)
        with mock.patch.object(paymob, "create_checkout", side_effect=paymob.PaymobError("down")):
            response = self.client.post(reverse("subscribe"), {"plan": self.plan.pk, "payment_method": "ONLINE"})
        self.assertContains(response, "Online payment is not available right now")
        self.assertEqual(Payment.objects.get().status, Payment.Status.FAILED)

    def free_code(self):
        return PromoCode.objects.create(
            code="FREE100", discount_type="PERCENTAGE", discount_value=Decimal("100"),
            expiry_date=timezone.localdate() + timedelta(days=5), max_uses=5,
        )

    def test_100_percent_code_by_card_starts_the_membership_and_opens_my_membership(self):
        self.free_code()
        self.client.force_login(self.member)
        with mock.patch.object(paymob, "create_checkout") as checkout:
            response = self.client.post(reverse("subscribe"), {
                "plan": self.plan.pk, "payment_method": "ONLINE", "promo_code": "FREE100",
            })
        self.assertRedirects(response, reverse("my_membership"))
        checkout.assert_not_called()
        payment = Payment.objects.get()
        self.assertEqual(payment.status, Payment.Status.PAID)
        self.assertEqual(payment.amount, Decimal("0.00"))
        self.assertTrue(Membership.objects.filter(member=self.member).exists())

    def test_100_percent_code_on_renew_by_card_opens_my_membership(self):
        self.free_code()
        today = timezone.localdate()
        membership = Membership.objects.create(
            member=self.member, plan=self.plan,
            start_date=today - timedelta(days=5), end_date=today + timedelta(days=25),
        )
        self.client.force_login(self.member)
        with mock.patch.object(paymob, "create_checkout") as checkout:
            response = self.client.post(reverse("renew_membership"), {
                "payment_method": "ONLINE", "promo_code": "FREE100",
            })
        self.assertRedirects(response, reverse("my_membership"))
        checkout.assert_not_called()
        membership.refresh_from_db()
        self.assertEqual(membership.end_date, today + timedelta(days=55))
        self.assertEqual(Payment.objects.get().status, Payment.Status.PAID)

    def test_card_needs_a_phone_number(self):
        self.client.force_login(self.no_phone)
        response = self.client.post(reverse("subscribe"), {"plan": self.plan.pk, "payment_method": "ONLINE"})
        self.assertContains(response, "Add your phone number")
        self.assertFalse(Payment.objects.exists())

    def test_successful_webhook_marks_paid_and_starts_the_membership(self):
        payment = self.online_payment()
        response = self.post_webhook(self.webhook_obj())
        self.assertEqual(response.status_code, 200)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.PAID)
        self.assertTrue(Membership.objects.filter(member=self.member).exists())

    def test_webhook_twice_is_paid_once(self):
        payment = self.online_payment()
        self.post_webhook(self.webhook_obj())
        self.post_webhook(self.webhook_obj())
        membership = Membership.objects.get(member=self.member)
        self.assertEqual(membership.end_date, timezone.localdate() + timedelta(days=30))
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.PAID)

    def test_wrong_signature_is_refused(self):
        payment = self.online_payment()
        response = self.post_webhook(self.webhook_obj(), signature="0" * 128)
        self.assertEqual(response.status_code, 403)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.PENDING)

    def test_webhook_input_checks(self):
        url = reverse("paymob_webhook")
        self.assertEqual(self.client.post(url, data="{}", content_type="application/json").status_code, 400)
        self.assertEqual(self.client.post(url + "?hmac=x", data="not json", content_type="application/json").status_code, 400)
        self.assertEqual(self.client.post(url + "?hmac=x", data="[]", content_type="application/json").status_code, 400)
        self.assertEqual(self.client.post(url + "?hmac=x", data='{"type": "TOKEN"}', content_type="application/json").status_code, 200)
        self.assertEqual(self.client.post(url + "?hmac=x", data='{"type": "TRANSACTION"}', content_type="application/json").status_code, 400)

    def test_declined_card_fails_the_payment(self):
        payment = self.online_payment()
        self.post_webhook(self.webhook_obj(success=False))
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.FAILED)
        self.assertFalse(Membership.objects.exists())

    def test_pending_refunded_or_voided_change_nothing(self):
        payment = self.online_payment()
        for change in ({"pending": True}, {"is_refunded": True}, {"is_voided": True}):
            self.post_webhook(self.webhook_obj(**change))
            payment.refresh_from_db()
            self.assertEqual(payment.status, Payment.Status.PENDING)

    def test_wrong_amount_currency_or_integration_is_not_paid(self):
        payment = self.online_payment()
        for change in ({"amount_cents": 100}, {"currency": "USD"}, {"integration_id": 1}):
            self.post_webhook(self.webhook_obj(**change))
            payment.refresh_from_db()
            self.assertEqual(payment.status, Payment.Status.PENDING)

    def test_unknown_order_is_ignored(self):
        self.online_payment(order_id="555")
        response = self.post_webhook(self.webhook_obj(order_id="999"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Payment.objects.get().status, Payment.Status.PENDING)

    def test_paid_card_that_cannot_start_a_membership_waits_for_the_admin(self):
        payment = self.online_payment()
        other_plan = MembershipPlan.objects.create(name="Annual", duration_days=365, price=Decimal("5000"))
        today = timezone.localdate()
        Membership.objects.create(
            member=self.member, plan=other_plan, start_date=today, end_date=today + timedelta(days=100),
        )
        self.post_webhook(self.webhook_obj())
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.PENDING)
        self.assertIn("Renew it instead", payment.review_note)
        self.assertIn(payment, list(payments.waiting_payments()))

    def test_return_page_with_a_good_signature_shows_the_payment(self):
        payment = self.online_payment()
        obj = self.webhook_obj()
        fields = paymob.fields_from_webhook(obj)
        params = {key: paymob._signature_value(fields, key) for key in paymob.SIGNATURE_KEYS}
        params["order"] = params.pop("order_id")
        params["hmac"] = signed(fields)
        self.client.force_login(self.member)
        response = self.client.get(reverse("payment_return"), params)
        self.assertRedirects(response, reverse("my_membership") + f"?payment={payment.pk}", fetch_redirect_response=False)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.PAID)

    def test_return_page_with_a_bad_signature_changes_nothing(self):
        payment = self.online_payment()
        response = self.client.get(reverse("payment_return"), {"order": "555", "success": "true", "hmac": "bad"})
        self.assertRedirects(response, reverse("my_membership"), fetch_redirect_response=False)
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.PENDING)

    def test_unpaid_card_payment_expires_after_an_hour(self):
        payment = self.online_payment()
        Payment.objects.filter(pk=payment.pk).update(payment_date=timezone.now() - timedelta(minutes=61))
        payments.expire_abandoned()
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.FAILED)

    def test_late_success_after_expiry_still_pays(self):
        payment = self.online_payment()
        payments.mark_failed(payment)
        self.post_webhook(self.webhook_obj())
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.PAID)