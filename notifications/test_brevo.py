"""Sending through Brevo's HTTPS API, the site address on Railway, and the email image.

No test here calls the network: urlopen is always replaced by a mock.
"""
import base64
import io
import json
import os
import subprocess
import sys
import urllib.error
from decimal import Decimal
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.staticfiles import finders
from django.core.mail import EmailMultiAlternatives
from django.test import SimpleTestCase, TestCase, override_settings

from accounts.models import User
from memberships import payments
from memberships.models import MembershipPlan, Payment

from . import brevo
from .models import EmailLog

PASSWORD = "Test-Pass-12345"
BREVO = {
    "default": {
        "BACKEND": "notifications.brevo.EmailBackend",
        "OPTIONS": {"api_key": "test-key", "timeout": 5},
    },
}


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def ok_response(*args, **kwargs):
    return FakeResponse(b'{"messageId": "<1@brevo>"}')


def message():
    email = EmailMultiAlternatives(
        "Your Nabd receipt", "Plain text", "Nabd Gym <hello@nabd.example>", ["Mona Saleh <mona@nabd.test>"],
    )
    email.attach_alternative("<p>HTML</p>", "text/html")
    email.attach("invoice.pdf", b"%PDF-1.4 test", "application/pdf")
    return email


class BrevoBackendTests(SimpleTestCase):
    def test_payload_has_sender_text_html_and_attachment(self):
        data = brevo.payload(message())
        self.assertEqual(data["sender"], {"name": "Nabd Gym", "email": "hello@nabd.example"})
        self.assertEqual(data["to"], [{"name": "Mona Saleh", "email": "mona@nabd.test"}])
        self.assertEqual(data["subject"], "Your Nabd receipt")
        self.assertEqual(data["textContent"], "Plain text")
        self.assertEqual(data["htmlContent"], "<p>HTML</p>")
        self.assertEqual(data["attachment"][0]["name"], "invoice.pdf")
        self.assertEqual(base64.b64decode(data["attachment"][0]["content"]), b"%PDF-1.4 test")

    @override_settings(MAILERS=BREVO)
    def test_send_posts_to_the_brevo_api_with_the_key(self):
        with mock.patch("notifications.brevo.urllib.request.urlopen", side_effect=ok_response) as opened:
            self.assertEqual(message().send(), 1)
        request = opened.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.brevo.com/v3/smtp/email")
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("Api-key"), "test-key")
        body = json.loads(request.data)
        self.assertEqual(body["to"][0]["email"], "mona@nabd.test")
        self.assertEqual(opened.call_args.kwargs["timeout"], 5)

    @override_settings(MAILERS=BREVO)
    def test_brevo_error_raises(self):
        error = urllib.error.HTTPError(
            brevo.API_URL, 401, "Unauthorized", {}, io.BytesIO(b'{"message":"Key not found"}'),
        )
        with mock.patch("notifications.brevo.urllib.request.urlopen", side_effect=error):
            with self.assertRaisesMessage(brevo.BrevoError, "Brevo answered 401"):
                message().send()

    @override_settings(MAILERS=BREVO)
    def test_no_connection_raises(self):
        with mock.patch("notifications.brevo.urllib.request.urlopen", side_effect=OSError("timed out")):
            with self.assertRaisesMessage(brevo.BrevoError, "Brevo did not answer"):
                message().send()

    @override_settings(MAILERS={"default": {"BACKEND": "notifications.brevo.EmailBackend", "OPTIONS": {"api_key": ""}}})
    def test_missing_key_raises_without_calling_the_network(self):
        with mock.patch("notifications.brevo.urllib.request.urlopen") as opened:
            with self.assertRaisesMessage(brevo.BrevoError, "BREVO_API_KEY"):
                message().send()
        opened.assert_not_called()


@override_settings(MAILERS=BREVO)
class BrevoInTheAppTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.member = User.objects.create_user(
            email="mona@nabd.test", password=PASSWORD, role=User.Role.MEMBER, first_name="Mona",
        )
        cls.plan = MembershipPlan.objects.create(name="Monthly", duration_days=30, price=Decimal("600.00"))

    def pay(self):
        with self.captureOnCommitCallbacks(execute=True):
            return payments.start_payment(self.member, self.plan, "CASH")

    def test_invoice_goes_through_brevo_and_is_logged_as_sent(self):
        with mock.patch("notifications.brevo.urllib.request.urlopen", side_effect=ok_response) as opened:
            self.pay()
        body = json.loads(opened.call_args.args[0].data)
        self.assertEqual(body["attachment"][0]["name"][-4:], ".pdf")
        self.assertTrue(base64.b64decode(body["attachment"][0]["content"]).startswith(b"%PDF"))
        log = EmailLog.objects.get()
        self.assertEqual(log.status, EmailLog.Status.SENT)

    def test_brevo_failure_is_logged_and_the_payment_stays_paid(self):
        error = urllib.error.HTTPError(brevo.API_URL, 400, "Bad Request", {}, io.BytesIO(b"sender not verified"))
        with mock.patch("notifications.brevo.urllib.request.urlopen", side_effect=error), \
                self.assertLogs("notifications.emails", level="ERROR"):
            payment = self.pay()
        payment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.PAID)
        log = EmailLog.objects.get()
        self.assertEqual(log.status, EmailLog.Status.FAILED)
        self.assertIn("Brevo answered 400", log.error)


def settings_in_a_new_process(**env):
    """Loads config.settings in a fresh Python with these environment variables."""
    clean = {key: value for key, value in os.environ.items()
             if not key.startswith(("RAILWAY_", "SITE_URL", "BREVO_", "HTTPS_ONLY", "DEFAULT_FROM_EMAIL"))}
    clean.update({"SITE_URL": "", "BREVO_API_KEY": "", "HTTPS_ONLY": "False", "DEFAULT_FROM_EMAIL": ""})
    clean.update(env)
    code = "import config.settings as s; print(s.SITE_URL); print(s.MAILERS['default']['BACKEND'])"
    return subprocess.run(
        [sys.executable, "-c", code], cwd=settings.BASE_DIR, env=clean,
        capture_output=True, text=True, timeout=60,
    )


class SiteAddressTests(SimpleTestCase):
    def test_railway_domain_is_used_for_links(self):
        result = settings_in_a_new_process(
            RAILWAY_ENVIRONMENT_NAME="production", RAILWAY_PUBLIC_DOMAIN="nabd-production.up.railway.app",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines()[0], "https://nabd-production.up.railway.app")

    def test_site_url_wins_over_the_railway_domain(self):
        result = settings_in_a_new_process(
            RAILWAY_ENVIRONMENT_NAME="production", RAILWAY_PUBLIC_DOMAIN="nabd.up.railway.app",
            SITE_URL="https://gym.example.com/",
        )
        self.assertEqual(result.stdout.splitlines()[0], "https://gym.example.com")

    def test_railway_without_an_address_refuses_to_start(self):
        result = settings_in_a_new_process(RAILWAY_ENVIRONMENT_NAME="production")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("do not point to localhost", result.stderr)

    def test_local_run_uses_localhost_and_the_terminal(self):
        result = settings_in_a_new_process()
        self.assertEqual(result.stdout.splitlines(), [
            "http://localhost:8000", "django.core.mail.backends.console.EmailBackend",
        ])

    def test_brevo_key_turns_on_brevo_and_needs_a_real_sender(self):
        result = settings_in_a_new_process(BREVO_API_KEY="key", DEFAULT_FROM_EMAIL="Nabd Gym <hello@nabd.example>")
        self.assertEqual(result.stdout.splitlines()[1], "notifications.brevo.EmailBackend")
        result = settings_in_a_new_process(BREVO_API_KEY="key")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("DEFAULT_FROM_EMAIL", result.stderr)


class EmailImageTests(SimpleTestCase):
    def test_email_image_is_in_the_static_files(self):
        path = finders.find("images/email-pulse.png")
        self.assertIsNotNone(path, "Create accounts/static/images/email-pulse.png (see the prompt) and commit it.")
        self.assertTrue(Path(path).read_bytes().startswith(b"\x89PNG"))