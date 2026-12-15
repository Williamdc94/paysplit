"""Notification emails: one simple, branded HTML + text email per in-app notification.

Rules: amounts in naira, no full account numbers, BVN or NIN (any run of 7+ digits is masked
to its last 4), and a link back to the relevant page. Sending happens after the database
commit, in the background; the cron job retries failures (see send_due_emails).
"""

import logging
import re
import uuid
from datetime import timedelta

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.template.loader import render_to_string
from django.utils import timezone

from core.money import format_naira

from .models import Notification

logger = logging.getLogger(__name__)

MAX_EMAIL_ATTEMPTS = 3
RETRY_AFTER = timedelta(minutes=5)
GIVE_UP_AFTER = timedelta(hours=24)

_LONG_DIGITS = re.compile(r"\d{7,}")


def mask_numbers(text) -> str:
    """Hide account numbers, BVNs, NINs and phone numbers: keep only the last 4 digits."""
    return _LONG_DIGITS.sub(lambda m: "****" + m.group()[-4:], str(text or ""))


def _link(path: str) -> str:
    return settings.FRONTEND_URL.rstrip("/") + path


def _hex(value) -> str:
    try:
        return uuid.UUID(str(value)).hex
    except (TypeError, ValueError):
        return ""


def _split_rows(cycle_id):
    from splits.models import Allocation, PayCycle

    cycle = PayCycle.objects.filter(id=cycle_id).first()
    if cycle is None:
        return [], None
    rows = []
    for a in Allocation.objects.filter(cycle=cycle).order_by("position"):
        kind = "wallet" if a.destination_type == "wallet" else "transfer"
        value = format_naira(a.amount) if a.amount else "Skipped (not enough left)"
        rows.append((f"{a.destination_name} ({kind})", value))
    return rows, cycle


def build_email(notification: Notification) -> dict:
    """Subject, intro, detail rows and a call-to-action for one notification."""
    n, d = notification, notification.data or {}
    rows, cta_label, cta_path, footnote = [], "Open PaySplit", "/dashboard", ""

    if n.type == Notification.Type.PAY_IN_RECEIVED:
        rows.append(("Amount received", format_naira(int(d.get("amount") or 0))))
        if d.get("fee"):
            rows.append(("Pay-in fee", format_naira(int(d["fee"]))))
        cta_label, cta_path = "View receipt", f"/transactions/payin_{_hex(d.get('pay_in_id'))}"
        footnote = "If automatic splitting is on, your split rules run on this money now."
    elif n.type == Notification.Type.SPLIT_COMPLETED:
        alloc_rows, cycle = _split_rows(d.get("cycle_id"))
        if cycle is not None:
            rows.append(("Salary", format_naira(cycle.pay_in_amount)))
            rows.extend(alloc_rows)
            rows.append(("Total allocated", format_naira(cycle.total_allocated)))
            rows.append(("Left unallocated", format_naira(cycle.leftover)))
        cta_label, cta_path = "See the split", "/transactions"
        footnote = "Bank transfers to beneficiaries may take a few minutes to complete. We'll email you if one fails."
    elif n.type == Notification.Type.TRANSFER_FAILED:
        rows.append(("Amount", format_naira(int(d.get("amount") or 0))))
        if d.get("reference"):
            rows.append(("Reference", d["reference"]))
        cta_label, cta_path = "View details", f"/transactions/alloc_{_hex(d.get('allocation_id'))}"
        footnote = "Nobody was paid twice: the money is back in your unallocated balance."
    elif n.type == Notification.Type.KYC_RESULT:
        verified = d.get("status") == "verified"
        rows.append(("Result", "Verified" if verified else "Not verified"))
        cta_label, cta_path = ("Go to your dashboard", "/dashboard") if verified else ("Contact support", "/kyc")

    return {
        "subject": f"PaySplit: {mask_numbers(n.title)}",
        "title": mask_numbers(n.title),
        "intro": mask_numbers(n.body),
        "rows": [(mask_numbers(k), mask_numbers(v)) for k, v in rows],
        "cta_label": cta_label,
        "cta_url": _link(cta_path),
        "footnote": footnote,
        "settings_url": _link("/settings"),
        "first_name": n.user.first_name,
    }


def render_email(notification: Notification) -> EmailMultiAlternatives:
    ctx = build_email(notification)
    text_lines = [f"Hi {ctx['first_name'] or 'there'},", "", ctx["title"], ctx["intro"], ""]
    text_lines += [f"{k}: {v}" for k, v in ctx["rows"]]
    text_lines += ["", f"{ctx['cta_label']}: {ctx['cta_url']}"]
    if ctx["footnote"]:
        text_lines += ["", ctx["footnote"]]
    text_lines += ["", "PaySplit, your salary split automatically."]
    message = EmailMultiAlternatives(ctx["subject"], "\n".join(text_lines), None, [notification.user.email])
    message.attach_alternative(render_to_string("notifications/email.html", ctx), "text/html")
    return message


def send_notification_email(notification_id) -> bool:
    """Send one notification's email at most once. Safe to call from several places at once."""
    with transaction.atomic():
        n = Notification.objects.select_for_update().select_related("user").filter(id=notification_id).first()
        if n is None or n.emailed_at is not None or n.email_attempts >= MAX_EMAIL_ATTEMPTS:
            return False
        n.email_attempts += 1
        n.last_email_attempt_at = timezone.now()
        try:
            render_email(n).send(fail_silently=False)
        except Exception as exc:  # noqa: BLE001 - recorded and retried by cron
            n.email_error = str(exc)[:255]
            n.save(update_fields=["email_attempts", "last_email_attempt_at", "email_error", "updated_at"])
            logger.warning("Notification email failed (notification=%s, attempt=%s)", n.id, n.email_attempts)
            return False
        n.emailed_at, n.email_error = timezone.now(), ""
        n.save(update_fields=["email_attempts", "last_email_attempt_at", "emailed_at", "email_error", "updated_at"])
        return True


def due_for_email(now=None):
    """Emails that failed (or whose background send never ran) and are worth another try."""
    now = now or timezone.now()
    return Notification.objects.filter(
        emailed_at__isnull=True,
        email_attempts__lt=MAX_EMAIL_ATTEMPTS,
        created_at__gte=now - GIVE_UP_AFTER,
        created_at__lte=now - RETRY_AFTER,
    ).exclude(last_email_attempt_at__gt=now - RETRY_AFTER)
