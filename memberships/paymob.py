import hashlib
import hmac
import json
import logging
import urllib.request
from urllib.parse import urlencode

from django.conf import settings
from django.core.exceptions import ValidationError

from . import payments


logger = logging.getLogger(__name__)


class PaymobError(Exception):
    pass


def is_ready():
    names = (
        "PAYMOB_SECRET_KEY",
        "PAYMOB_PUBLIC_KEY",
        "PAYMOB_HMAC_SECRET",
        "PAYMOB_INTEGRATION_ID",
    )
    values = {name: getattr(settings, name, "") for name in names}
    if any(not value or str(value).startswith("<") for value in values.values()):
        return False
    secret = str(values["PAYMOB_SECRET_KEY"])
    public = str(values["PAYMOB_PUBLIC_KEY"])
    integration = str(values["PAYMOB_INTEGRATION_ID"])
    return (
        secret.startswith("egy_sk_test_")
        and public.startswith("egy_pk_test_")
        and integration.isdigit()
    )


def send_request(body):
    secret = settings.PAYMOB_SECRET_KEY
    data = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(
        "https://accept.paymob.com/v1/intention/",
        data=data,
        method="POST",
        headers={
            "Authorization": f"Token {secret}",
            "Content-Type": "application/json",
            "User-Agent": "Nabd/1.0",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            status = getattr(response, "status", 200)
            logger.info("Paymob intention response status %s", status)
            return json.loads(response.read().decode("utf-8"))
    except (OSError, ValueError) as error:
        raise PaymobError("Paymob did not answer.") from error


def create_checkout(payment, webhook_url, return_url):
    amount = int(payment.amount * 100)
    body = {
        "amount": amount,
        "currency": "EGP",
        "payment_methods": [int(settings.PAYMOB_INTEGRATION_ID)],
        "items": [{
            "name": payment.plan.name[:50],
            "amount": amount,
            "quantity": 1,
        }],
        "billing_data": {
            "first_name": payment.member.first_name or "Member",
            "last_name": payment.member.last_name or "Member",
            "email": payment.member.email or "",
            "phone_number": payment.member.phone or "",
        },
        "special_reference": payment.invoice_number,
        "expiration": 3600,
        "redirection_url": return_url,
    }
    if webhook_url.startswith("https"):
        body["notification_url"] = webhook_url
    try:
        response = send_request(body)
        payment.provider_reference = str(response["intention_order_id"])
        payment.save(update_fields=["provider_reference"])
        client_secret = response["client_secret"]
    except (OSError, ValueError, KeyError) as error:
        raise PaymobError("Paymob did not answer.") from error
    query = urlencode({
        "publicKey": settings.PAYMOB_PUBLIC_KEY,
        "clientSecret": client_secret,
    })
    return f"https://accept.paymob.com/unifiedcheckout/?{query}"


SIGNATURE_KEYS = (
    "amount_cents",
    "created_at",
    "currency",
    "error_occured",
    "has_parent_transaction",
    "id",
    "integration_id",
    "is_3d_secure",
    "is_auth",
    "is_capture",
    "is_refunded",
    "is_standalone_payment",
    "is_voided",
    "order_id",
    "owner",
    "pending",
    "source_data.pan",
    "source_data.sub_type",
    "source_data.type",
    "success",
)


def _signature_value(fields, key):
    value = fields.get(key)
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return ""
    return str(value)


def signature_ok(fields, received):
    text = "".join(_signature_value(fields, key) for key in SIGNATURE_KEYS)
    digest = hmac.new(
        settings.PAYMOB_HMAC_SECRET.encode("utf-8"),
        text.encode("utf-8"),
        hashlib.sha512,
    ).hexdigest()
    try:
        return hmac.compare_digest(digest.encode(), str(received).encode())
    except (TypeError, AttributeError):
        return False


def fields_from_webhook(obj):
    source = obj.get("source_data") or {}
    fields = dict(obj)
    order = obj.get("order") or {}
    fields["order_id"] = order.get("id")
    fields["source_data.pan"] = source.get("pan")
    fields["source_data.sub_type"] = source.get("sub_type")
    fields["source_data.type"] = source.get("type")
    return fields


def fields_from_return(params):
    fields = {key: params.get(key) for key in params.keys()}
    fields["order_id"] = params.get("order", params.get("order_id"))
    source = {}
    for key in ("pan", "sub_type", "type"):
        if f"source_data.{key}" in params:
            source[key] = params[f"source_data.{key}"]
    fields["source_data.pan"] = source.get("pan")
    fields["source_data.sub_type"] = source.get("sub_type")
    fields["source_data.type"] = source.get("type")
    return fields


def handle_result(fields):
    order_id = fields.get("order_id")
    if order_id is None:
        return None
    payment = payments.Payment.objects.filter(
        payment_method=payments.Payment.PaymentMethod.ONLINE,
        provider_reference=str(order_id),
    ).first()
    if payment is None:
        return None
    if _signature_value(fields, "pending") == "true":
        return payment
    if _signature_value(fields, "is_refunded") == "true":
        return payment
    if _signature_value(fields, "is_voided") == "true":
        return payment

    if _signature_value(fields, "success") != "true":
        if not payment.review_note:
            payments.mark_failed(payment)
        return payment

    amount_cents = fields.get("amount_cents")
    currency = fields.get("currency")
    integration_id = fields.get("integration_id")
    if (
        str(amount_cents) != str(int(payment.amount * 100))
        or str(currency) != "EGP"
        or str(integration_id) != str(settings.PAYMOB_INTEGRATION_ID)
    ):
        logger.info("Paymob payment mismatch for invoice %s", payment.invoice_number)
        return payment

    try:
        return payments.mark_paid(payment)
    except ValidationError as error:
        return payments.hold_for_admin(payment, error.messages[0])
