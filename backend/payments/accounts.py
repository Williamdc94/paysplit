"""Creating the user's HePaid wallet (their collection account)."""

import hashlib
import json

from django.db import transaction

from . import hepaid
from .models import CollectionAccount


class CollectionAccountError(Exception):
    pass


def save_wallet_data(account, data):
    accounts = ((data or {}).get("fundingAccount") or {}).get("accounts") or []
    first = accounts[0] if accounts else {}
    account.hepaid_wallet_id = str(data.get("id") or account.hepaid_wallet_id)
    account.status = data.get("status") or account.status
    account.currency = data.get("currency") or account.currency
    account.bank_name = first.get("bankName") or account.bank_name
    account.bank_code = first.get("bankCode") or account.bank_code
    account.account_number = first.get("accountNumber") or account.account_number
    account.account_name = first.get("accountName") or account.account_name
    account.other_accounts = accounts[1:]
    account.save()


def wallet_reference_for(user) -> str:
    return f"psw-{user.id.hex}"  # HePaid pattern ^[A-Za-z0-9_.:-]+$, and not a bare UUID


def ensure_collection_account(user, *, id_type: str, id_number: str) -> CollectionAccount:
    """Create (or recover) the user's HePaid wallet. The raw BVN/NIN is used in memory only.

    Idempotent: the Idempotency-Key is derived from the exact request body, so a retry of the same
    request replays HePaid's stored answer; a wallet that already exists is fetched instead.
    """
    existing = CollectionAccount.objects.filter(user=user).first()
    if existing is not None and existing.status in ("Active", "Pending"):
        return existing

    reference = wallet_reference_for(user)
    payload = {
        "reference": reference,
        "email": user.email,
        "external_id": str(user.id),
        "name": user.full_name or user.email,
        "identity_type": "Bvn" if id_type == "bvn" else "Nin",
        "identity_number": id_number,
    }
    body_hash = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:24]
    client = hepaid.get_client()
    try:
        data = client.create_wallet(**payload, idempotency_key=f"{reference}:{body_hash}")
    except hepaid.HePaidRequestError as exc:
        if exc.code in ("customer_has_wallet", "duplicate_reference"):
            data = client.get_wallet(reference)
        else:
            raise CollectionAccountError(str(exc)) from exc

    with transaction.atomic():
        account, _ = CollectionAccount.objects.select_for_update().get_or_create(
            user=user, defaults={"reference": reference, "status": data.get("status") or "Pending"}
        )
        save_wallet_data(account, data)
    return account
