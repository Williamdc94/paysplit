"""Admin-only: credit a user's collection wallet with HePaid TEST money, to simulate a salary pay-in.

Runs only from a server shell (e.g. the Render Shell). It never records the pay-in itself: the credit
shows up in the wallet's HePaid statement as a `Credit`, and the cron poll (or --poll-now) records it
through the same path as a real bank transfer, so this exercises the real pipeline end to end.

Without --confirm it is a dry run. It refuses to run unless HePaid reports the organization balance
is in Test mode. Re-running with the same --reference never credits twice (HePaid idempotency).

    python manage.py send_test_credit --email user@example.com --amount 600000
    python manage.py send_test_credit --email user@example.com --amount 600000 --confirm --poll-now
"""

import re
import uuid

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from core.money import format_naira
from payments import hepaid
from payments.models import CollectionAccount
from payments.payins import poll_wallet_pay_ins
from payments.transfers import dispatch_pending_for_cycle
from splits.models import Allocation

NAIRA_RE = re.compile(r"^\d{1,12}(\.\d{1,2})?$")
REFERENCE_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,100}$")


def naira_to_kobo(text: str) -> int:
    """'600000' or '600000.50' -> integer kobo, without floats."""
    if not NAIRA_RE.match(text):
        raise CommandError("Amount must be in naira, e.g. 600000 or 600000.50")
    whole, _, frac = text.partition(".")
    return int(whole) * 100 + int((frac + "00")[:2])


class Command(BaseCommand):
    help = "Credit a user's HePaid collection wallet with TEST money (simulated pay-in)."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)
        parser.add_argument("--amount", required=True, help="Amount in naira, e.g. 600000")
        parser.add_argument("--reference", help="Reuse to safely retry a credit whose outcome was unknown")
        parser.add_argument("--confirm", action="store_true", help="Actually send the credit (default: dry run)")
        parser.add_argument("--poll-now", action="store_true", help="Record the pay-in now instead of waiting for cron")

    def handle(self, *args, **opts):
        amount = naira_to_kobo(opts["amount"])
        if amount < 100:
            raise CommandError("HePaid's minimum is 100 kobo (1 naira).")
        reference = opts["reference"] or f"pstest-{uuid.uuid4().hex[:16]}"
        if not REFERENCE_RE.match(reference):
            raise CommandError("Reference may use letters, digits and . _ : - only (max 100).")

        user = get_user_model().objects.filter(email__iexact=opts["email"].strip()).first()
        if user is None:
            raise CommandError("No user with that email.")
        account = CollectionAccount.objects.filter(user=user).first()
        if not user.is_kyc_verified or account is None or account.status != "Active":
            raise CommandError("The user must be KYC-verified with an Active collection account.")

        client = hepaid.get_client()
        balances = client.get_balances() or []
        ngn = next((b for b in balances if b.get("currency") == "NGN"), None)
        if ngn is None or ngn.get("mode") != "Test":
            raise CommandError("Refusing: HePaid did not report a Test-mode NGN balance. This command is test-only.")
        if int(ngn.get("available") or 0) < amount:
            raise CommandError(f"Not enough test balance ({format_naira(int(ngn.get('available') or 0))}).")

        self.stdout.write(f"Wallet {account.reference}: credit {format_naira(amount)} TEST money, reference {reference}")
        if not opts["confirm"]:
            self.stdout.write("Dry run. Add --confirm to send it.")
            return

        try:
            credit = client.credit_wallet(wallet_reference=account.reference, reference=reference, amount=amount,
                                          narration="PaySplit test salary")
        except hepaid.HePaidUnavailable as exc:
            raise CommandError(f"Outcome unknown ({exc}). Re-run with --reference {reference} to retry safely.")
        except hepaid.HePaidRequestError as exc:
            raise CommandError(f"HePaid refused the credit: {exc.code} {exc}")
        self.stdout.write(self.style.SUCCESS(f"Credited {format_naira(int(credit.get('amount') or amount))}."))

        if opts["poll_now"]:
            recorded = poll_wallet_pay_ins(account, client=client)
            self.stdout.write(f"Poll recorded {recorded} new pay-in(s); the split ran if automation is on.")
            # The split hands transfers to a background thread, which dies when this short-lived
            # command exits. Send any not-yet-attempted transfers here, synchronously. This is the
            # same idempotent path (row lock + deterministic reference), so nothing is sent twice.
            cycle_ids = set(Allocation.objects.filter(
                cycle__user=user, status=Allocation.Status.PENDING_TRANSFER, dispatch_attempts=0,
            ).values_list("cycle_id", flat=True))
            for cycle_id in cycle_ids:
                dispatch_pending_for_cycle(cycle_id)
            if cycle_ids:
                self.stdout.write("Beneficiary transfers sent; their outcome arrives by webhook or the next cron run.")
        else:
            self.stdout.write("The next cron run (within 10 minutes) records the pay-in and runs the split.")
