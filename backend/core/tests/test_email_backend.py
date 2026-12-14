import logging
from unittest import mock

import pytest
import requests
from django.core.mail import EmailMultiAlternatives, get_connection, send_mail

from core.email import ZeptoMailBackend, ZeptoMailError, build_payload

BACKEND = "core.email.ZeptoMailBackend"
TOKEN = "test-token-abc123"


def _response(status=201, json_body=None):
    r = mock.Mock(status_code=status, text=str(json_body))
    r.json.return_value = json_body if json_body is not None else {"data": [{"code": "EM_104", "message": "Email request received"}]}
    return r


@pytest.fixture
def zepto(settings):
    settings.EMAIL_BACKEND = BACKEND
    settings.ZEPTOMAIL_API_TOKEN = TOKEN
    settings.ZEPTOMAIL_API_URL = "https://api.zeptomail.test/v1.1/email"
    settings.DEFAULT_FROM_EMAIL = "PaySplit <no-reply@paysplit.test>"
    with mock.patch("core.email.requests.post", return_value=_response()) as post:
        yield post


def test_send_mail_posts_to_zeptomail_with_token_header(zepto):
    sent = send_mail("Your code", "Code is 123456", None, ["Ada <ada@example.com>"])
    assert sent == 1
    url = zepto.call_args.args[0]
    kwargs = zepto.call_args.kwargs
    assert url == "https://api.zeptomail.test/v1.1/email"
    assert kwargs["headers"]["Authorization"] == f"Zoho-enczapikey {TOKEN}"
    assert kwargs["timeout"]
    assert kwargs["json"] == {
        "from": {"address": "no-reply@paysplit.test", "name": "PaySplit"},
        "to": [{"email_address": {"address": "ada@example.com", "name": "Ada"}}],
        "subject": "Your code",
        "textbody": "Code is 123456",
    }


def test_html_alternative_cc_bcc_and_reply_to(zepto):
    msg = EmailMultiAlternatives("Hi", "plain", "x@paysplit.test", ["a@example.com"], cc=["c@example.com"],
                                 bcc=["b@example.com"], reply_to=["r@example.com"])
    msg.attach_alternative("<p>html</p>", "text/html")
    payload = build_payload(msg)
    assert payload["textbody"] == "plain"
    assert payload["htmlbody"] == "<p>html</p>"
    assert payload["cc"] == [{"email_address": {"address": "c@example.com"}}]
    assert payload["bcc"] == [{"email_address": {"address": "b@example.com"}}]
    assert payload["reply_to"] == [{"address": "r@example.com"}]


def test_token_pasted_with_prefix_is_accepted(zepto):
    ZeptoMailBackend(token=f"Zoho-enczapikey {TOKEN}").send_messages(
        [EmailMultiAlternatives("s", "b", None, ["a@example.com"])])
    assert zepto.call_args.kwargs["headers"]["Authorization"] == f"Zoho-enczapikey {TOKEN}"


def test_rejection_raises_and_logs_error_without_token(zepto, caplog):
    zepto.return_value = _response(400, {"error": {
        "code": "TM_4001", "message": "Access Denied",
        "details": [{"code": "SERR_157", "message": "Sender address not verified", "target": "from"}],
        "request_id": "req-1"}})
    with caplog.at_level(logging.ERROR, logger="core.email"), pytest.raises(ZeptoMailError) as exc:
        send_mail("s", "b", None, ["a@example.com"])
    assert "Sender address not verified" in str(exc.value)
    assert "TM_4001" in caplog.text and "SERR_157" in caplog.text and "target: from" in caplog.text
    assert TOKEN not in caplog.text and TOKEN not in str(exc.value)


def test_fail_silently_returns_zero(zepto):
    zepto.return_value = _response(500, {"error": {"code": "GE_102", "message": "Internal error"}})
    assert send_mail("s", "b", None, ["a@example.com"], fail_silently=True) == 0


def test_network_error_raises_cleanly(zepto, caplog):
    zepto.side_effect = requests.ConnectTimeout("connect timeout to host with token " + TOKEN)
    with caplog.at_level(logging.ERROR, logger="core.email"), pytest.raises(ZeptoMailError):
        send_mail("s", "b", None, ["a@example.com"])
    assert TOKEN not in caplog.text


def test_missing_token_refuses_to_send(zepto, settings):
    settings.ZEPTOMAIL_API_TOKEN = ""
    with pytest.raises(ZeptoMailError):
        get_connection(BACKEND).send_messages([EmailMultiAlternatives("s", "b", None, ["a@example.com"])])
    zepto.assert_not_called()


def test_otp_email_goes_through_zeptomail(zepto, db):
    from accounts.models import User
    from accounts.services import issue_email_otp

    user = User.objects.create_user(email="new@example.com", password="Pass-word-123")
    assert issue_email_otp(user) is True
    payload = zepto.call_args.kwargs["json"]
    assert payload["to"][0]["email_address"]["address"] == "new@example.com"
    assert payload["subject"] == "Your PaySplit verification code"
