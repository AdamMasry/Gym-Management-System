import hmac
import hashlib

from django.test import TestCase, override_settings

from memberships import paymob


@override_settings(
    PAYMOB_SECRET_KEY="egy_sk_test_fake",
    PAYMOB_PUBLIC_KEY="egy_pk_test_fake",
    PAYMOB_HMAC_SECRET="paymob-hmac-fake",
    PAYMOB_INTEGRATION_ID="123456",
)
class PaymobTests(TestCase):
    def test_ready_requires_test_keys(self):
        self.assertTrue(paymob.is_ready())

    @override_settings(PAYMOB_SECRET_KEY="egy_sk_live_fake")
    def test_live_secret_is_not_ready(self):
        self.assertFalse(paymob.is_ready())

    def test_published_signature_text(self):
        fields = {
            "amount_cents": 100000,
            "created_at": "2024-06-13T11:33:44.592345",
            "currency": "EGP",
            "error_occured": False,
            "has_parent_transaction": False,
            "id": 192036465,
            "integration_id": 4097558,
            "is_3d_secure": True,
            "is_auth": False,
            "is_capture": False,
            "is_refunded": False,
            "is_standalone_payment": True,
            "is_voided": False,
            "order_id": 217503754,
            "owner": 302852,
            "pending": False,
            "source_data.pan": "2346",
            "source_data.sub_type": "MasterCard",
            "source_data.type": "card",
            "success": True,
        }
        text = (
            "1000002024-06-13T11:33:44.592345EGPfalsefalse"
            "1920364654097558truefalsefalsefalsetruefalse"
            "217503754302852false2346MasterCardcardtrue"
        )
        digest = hmac.new(
            b"paymob-hmac-fake",
            text.encode("utf-8"),
            hashlib.sha512,
        ).hexdigest()
        self.assertTrue(paymob.signature_ok(fields, digest))
