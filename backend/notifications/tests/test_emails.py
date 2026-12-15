import re
from datetime import timedelta

import pytest
from django.core import mail
from django.utils import timezone

from conftest import NAIRA
from notifications.emails import due_for_email, mask_numbers, send_notification_email
from notifications.models import Notification
from notifications.services import notify
from payments.cron import run_cron
from payments.payins import poll_wallet_pay_ins

T = Notification.Type


def _html(message):
    return message.alternatives[0][0]


def _no_long_digits(message):
    for text in (message.subject, message.body, _html(message)):
        # Allow the hex ids inside links; check visible text runs of 7+ digits only.
        visible = re.sub(r'href="[^"]*"', "", text)
        assert not re.search(r"(?<![0-9a-f])\d{7,}(?![0-9a-f])", visible), text


@pytest.fixture
def ready(example_setup, verified_user):
    return {**example_setup, "user": verified_user, "account": verified_user.collection_account}


def test_pay_in_and_split_emails_for_the_600k_example(ready, fake_hepaid, settings):
    settings.FRONTEND_URL = "https://paysplit.example"
    fake_hepaid.add_statement_entry(ready["account"].reference, reference="va-dec", amount=600_000 * NAIRA)
    mail.outbox.clear()
    poll_wallet_pay_ins(ready["account"])

    subjects = [m.subject for m in mail.outbox]
    assert len(subjects) == 2 and subjects[0] == "PaySplit: ₦600,000.00 received"
    assert subjects[1].startswith("PaySplit: Your ") and subjects[1].endswith("split is done")
    pay_in, split = mail.outbox
    assert pay_in.to == [ready["user"].email]
    assert "₦600,000.00" in pay_in.body and "https://paysplit.example/transactions/payin_" in pay_in.body

    html = _html(split)
    for text in ("Emergency (wallet)", "₦60,000.00", "Mum (transfer)", "₦100,000.00", "Brother (transfer)",
                 "₦50,000.00", "House fund (wallet)", "₦200,000.00", "Total allocated", "₦410,000.00",
                 "Left unallocated", "₦190,000.00"):
        assert text in html, text
    for m in mail.outbox:
        _no_long_digits(m)
    assert Notification.objects.filter(emailed_at__isnull=True).count() == 0


def test_transfer_failed_email_masks_account_numbers(user):
    mail.outbox.clear()
    notify(user, T.TRANSFER_FAILED, "Transfer to Mum failed",
           "The money is back in your unallocated balance. Account 0123456789 is dormant.",
           {"allocation_id": "8c1c0b3c-2b7a-4f7b-9d3c-3a1f0e9d2c11", "reference": "ps-abc-002", "amount": 100_000 * NAIRA})
    (message,) = mail.outbox
    assert "****6789" in message.body and "0123456789" not in message.body + _html(message)
    assert "₦100,000.00" in _html(message) and "ps-abc-002" in message.body
    assert "/transactions/alloc_8c1c0b3c2b7a4f7b9d3c3a1f0e9d2c11" in message.body


@pytest.mark.parametrize("status, expected", [("verified", "Verified"), ("failed", "Not verified")])
def test_kyc_result_email(user, status, expected):
    mail.outbox.clear()
    notify(user, T.KYC_RESULT, "Identity result", "Body.", {"status": status})
    assert expected in _html(mail.outbox[0])


def test_mask_numbers():
    assert mask_numbers("BVN 22222222222 and acct 0123456789, ref ps-1-002, ₦600,000.00") == \
        "BVN ****2222 and acct ****6789, ref ps-1-002, ₦600,000.00"


def test_failed_send_is_recorded_then_retried_by_cron_and_never_sent_twice(user, settings, monkeypatch):
    from django.core.mail import EmailMultiAlternatives

    calls = {"n": 0}
    real_send = EmailMultiAlternatives.send

    def flaky_send(self, fail_silently=False):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("ZeptoMail rejected the email: HTTP 500")
        return real_send(self, fail_silently=fail_silently)

    monkeypatch.setattr(EmailMultiAlternatives, "send", flaky_send)
    mail.outbox.clear()
    n = notify(user, T.KYC_RESULT, "Identity verified", "", {"status": "verified"})
    n.refresh_from_db()
    assert n.emailed_at is None and n.email_attempts == 1 and "HTTP 500" in n.email_error
    assert len(mail.outbox) == 0

    # Too soon: the cron waits 5 minutes before retrying.
    assert not due_for_email().filter(id=n.id).exists()
    later = timezone.now() + timedelta(minutes=6)
    assert run_cron(now=later)["emails_retried"] == 1
    n.refresh_from_db()
    assert n.emailed_at is not None and n.email_error == "" and len(mail.outbox) == 1

    # Already sent: further calls do nothing.
    assert send_notification_email(n.id) is False
    assert run_cron(now=later + timedelta(minutes=10))["emails_retried"] == 0
    assert len(mail.outbox) == 1


def test_gives_up_after_three_attempts(user, monkeypatch):
    from django.core.mail import EmailMultiAlternatives

    monkeypatch.setattr(EmailMultiAlternatives, "send", lambda self, fail_silently=False: (_ for _ in ()).throw(RuntimeError("down")))
    n = notify(user, T.KYC_RESULT, "Identity verified", "", {"status": "verified"})
    for _ in range(5):
        send_notification_email(n.id)
    n.refresh_from_db()
    assert n.email_attempts == 3 and n.emailed_at is None
