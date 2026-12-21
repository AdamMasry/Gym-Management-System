"""An email backend that sends through Brevo's HTTPS API instead of SMTP.

Railway blocks outgoing SMTP on the trial plan, but HTTPS works. Turn it on
by setting BREVO_API_KEY (see config/settings.py). Django uses it like any
other backend, so EmailMultiAlternatives(...).send() goes through here.
"""
import base64
import json
import urllib.error
import urllib.request
from email.utils import parseaddr

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend

API_URL = "https://api.brevo.com/v3/smtp/email"


class BrevoError(Exception):
    pass


def address(text):
    name, email = parseaddr(text)
    result = {"email": email}
    if name:
        result["name"] = name
    return result


def payload(message):
    data = {
        "sender": address(message.from_email or settings.DEFAULT_FROM_EMAIL),
        "to": [address(to) for to in message.to],
        "subject": message.subject,
        "textContent": message.body,
    }
    if message.cc:
        data["cc"] = [address(cc) for cc in message.cc]
    if message.bcc:
        data["bcc"] = [address(bcc) for bcc in message.bcc]
    if message.reply_to:
        data["replyTo"] = address(message.reply_to[0])
    for alternative in getattr(message, "alternatives", []):
        content, mimetype = alternative[0], alternative[1]
        if mimetype == "text/html":
            data["htmlContent"] = content
    attachments = []
    for attachment in message.attachments:
        filename, content = attachment[0], attachment[1]
        if isinstance(content, str):
            content = content.encode("utf-8")
        attachments.append({
            "name": filename,
            "content": base64.b64encode(content).decode("ascii"),
        })
    if attachments:
        data["attachment"] = attachments
    return data


def post(api_key, data, timeout):
    request = urllib.request.Request(
        API_URL,
        data=json.dumps(data).encode("utf-8"),
        method="POST",
        headers={
            "api-key": api_key,
            "accept": "application/json",
            "content-type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", "replace")[:150]
        raise BrevoError(f"Brevo answered {error.code}: {detail}") from error
    except (OSError, ValueError) as error:
        raise BrevoError(f"Brevo did not answer: {error}") from error


class EmailBackend(BaseEmailBackend):
    def __init__(self, *, api_key="", timeout=20, **kwargs):
        super().__init__(**kwargs)
        self.api_key = api_key
        self.timeout = timeout

    def send_messages(self, email_messages):
        sent = 0
        for message in email_messages:
            if not message.recipients():
                continue
            try:
                if not self.api_key:
                    raise BrevoError("BREVO_API_KEY is not set.")
                post(self.api_key, payload(message), self.timeout)
            except BrevoError:
                if not self._fail_silently:
                    raise
                continue
            sent += 1
        return sent