"""Django email backend that sends through ZeptoMail's HTTP API.

Render's free plan blocks outbound SMTP ports, so mail goes over HTTPS instead:
POST {ZEPTOMAIL_API_URL} with header ``Authorization: Zoho-enczapikey <token>``.
Every existing ``send_mail`` / ``EmailMessage`` call keeps working unchanged.

The token is never logged. On failure we log ZeptoMail's error code and message.
"""

import logging
from email.utils import parseaddr

import requests
from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend

logger = logging.getLogger(__name__)

TOKEN_PREFIX = "Zoho-enczapikey"


class ZeptoMailError(Exception):
    pass


def _address(value: str) -> dict:
    name, address = parseaddr(value)
    out = {"address": address}
    if name:
        out["name"] = name
    return out


def _recipients(values) -> list[dict]:
    return [{"email_address": _address(v)} for v in values]


def build_payload(message) -> dict:
    payload = {
        "from": _address(message.from_email or settings.DEFAULT_FROM_EMAIL),
        "to": _recipients(message.to),
        "subject": message.subject,
    }
    if message.cc:
        payload["cc"] = _recipients(message.cc)
    if message.bcc:
        payload["bcc"] = _recipients(message.bcc)
    if message.reply_to:
        payload["reply_to"] = [_address(v) for v in message.reply_to]

    html = None
    for content, mimetype in getattr(message, "alternatives", []) or []:
        if mimetype == "text/html":
            html = content
    if getattr(message, "content_subtype", "plain") == "html":
        html = message.body
    else:
        payload["textbody"] = message.body
    if html:
        payload["htmlbody"] = html
    return payload


def describe_error(response) -> str:
    """ZeptoMail's error as a short string: code, message and detail messages. No secrets."""
    try:
        err = response.json().get("error") or {}
    except ValueError:
        return f"HTTP {response.status_code}: {response.text[:300]}"
    details = "; ".join(
        f"{d.get('code', '')} {d.get('message', '')}".strip() + (f" (target: {d['target']})" if d.get("target") else "")
        for d in err.get("details") or []
    )
    parts = [f"HTTP {response.status_code}", err.get("code", ""), err.get("message", "")]
    if details:
        parts.append(f"details: {details}")
    if err.get("request_id"):
        parts.append(f"request_id: {err['request_id']}")
    return " | ".join(p for p in parts if p)


class ZeptoMailBackend(BaseEmailBackend):
    def __init__(self, fail_silently=False, token=None, url=None, timeout=None, **kwargs):
        super().__init__(fail_silently=fail_silently, **kwargs)
        token = (token or settings.ZEPTOMAIL_API_TOKEN or "").strip()
        if token.startswith(TOKEN_PREFIX):  # accept the token pasted with its prefix too
            token = token[len(TOKEN_PREFIX):].strip()
        self.token = token
        self.url = url or settings.ZEPTOMAIL_API_URL
        self.timeout = timeout or settings.EMAIL_TIMEOUT

    def send_messages(self, email_messages):
        sent = 0
        for message in email_messages:
            if not message.recipients():
                continue
            try:
                self._send(message)
                sent += 1
            except Exception:
                if not self.fail_silently:
                    raise
        return sent

    def _send(self, message):
        if not self.token:
            logger.error("ZeptoMail: no API token configured (set ZEPTOMAIL_API_TOKEN)")
            raise ZeptoMailError("ZeptoMail API token is not configured")
        try:
            response = requests.post(
                self.url,
                json=build_payload(message),
                headers={
                    "Authorization": f"{TOKEN_PREFIX} {self.token}",
                    "Accept": "application/json",
                    "Content-Type": "application/json",
                },
                timeout=self.timeout,
            )
        except requests.RequestException as exc:
            logger.error("ZeptoMail: request failed: %s", type(exc).__name__)
            raise ZeptoMailError(f"ZeptoMail request failed: {type(exc).__name__}") from None
        if response.status_code >= 300:
            detail = describe_error(response)
            logger.error("ZeptoMail: send rejected: %s", detail)
            raise ZeptoMailError(f"ZeptoMail rejected the email: {detail}")
        return response
