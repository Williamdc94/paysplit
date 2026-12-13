from django.db import transaction
from django.utils import timezone

from core.exceptions import Conflict
from ledger import services as ledger
from ledger.models import LedgerAccount

from .models import SavingsWallet


def archive_wallet(wallet: SavingsWallet) -> None:
    """Wallets are never hard-deleted once they may hold money: archive, and pause their rules."""
    with transaction.atomic():
        wallet = SavingsWallet.objects.select_for_update().get(pk=wallet.pk)
        account = LedgerAccount.objects.filter(wallet=wallet).first()
        if account is not None and ledger.get_balance(account) != 0:
            raise Conflict("This wallet still holds money and cannot be deleted.")
        wallet.rules.update(is_active=False)
        wallet.is_archived = True
        wallet.archived_at = timezone.now()
        wallet.save(update_fields=["is_archived", "archived_at", "updated_at"])
