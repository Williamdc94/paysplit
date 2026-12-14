"""In-memory HePaid stand-in with the same interface and error semantics as payments.hepaid.HePaidClient."""

import uuid

from payments.hepaid import HePaidRequestError, HePaidUnavailable


def _not_found():
    return HePaidRequestError("Nothing matches that reference.", status=404, code="not_found")


class FakeHePaid:
    def __init__(self):
        self.calls = []  # (method, kwargs)
        self.transfers = {}  # reference -> TransferDto
        self.transfer_bodies = {}  # reference -> body first sent (idempotency check)
        self.wallets = {}  # reference -> WalletDto
        self.statements = {}  # wallet reference -> statement entries, newest first
        self.idempotency = {}  # key -> response
        self.invalid_accounts = set()
        self.transfer_fee = 5000
        self.wallet_status = "Active"
        self.balances = {}  # wallet reference -> (available, inTransit)
        self.fail = {}  # method -> list of exceptions raised on the next calls
        self.lose_next_transfer_response = False  # create the transfer, then "time out"
        self.next_transfer_status = "Pending"
        self.org_balance = {"currency": "NGN", "mode": "Test", "available": 100_000_000_00, "inTransit": 0}

    def _record(self, method, **kwargs):
        self.calls.append((method, kwargs))
        queue = self.fail.get(method)
        if queue:
            raise queue.pop(0)

    def count(self, method):
        return sum(1 for m, _ in self.calls if m == method)

    # --- banks ---------------------------------------------------------------
    def list_banks(self, currency="NGN"):
        self._record("list_banks")
        return [{"code": "058", "name": "GTBank", "logoUrl": None},
                {"code": "044", "name": "Access Bank", "logoUrl": None}]

    def resolve_account(self, bank_code, account_number, currency="NGN"):
        self._record("resolve_account", bank_code=bank_code, account_number=account_number)
        if account_number in self.invalid_accounts:
            raise HePaidRequestError("No account matches.", status=422, code="invalid_recipient")
        return {"bankCode": bank_code, "accountNumber": account_number,
                "accountName": f"TEST ACCOUNT {account_number[-4:]}", "bankName": "GTBank"}

    # --- wallets ---------------------------------------------------------------
    def create_wallet(self, *, reference, email, external_id, name, identity_type, identity_number,
                      idempotency_key, currency="NGN"):
        self._record("create_wallet", reference=reference, identity_type=identity_type,
                     identity_number=identity_number, idempotency_key=idempotency_key)
        if idempotency_key in self.idempotency:
            return self.idempotency[idempotency_key]
        if reference in self.wallets:
            raise HePaidRequestError("Customer already has a wallet.", status=409, code="customer_has_wallet")
        wallet = {
            "id": str(uuid.uuid4()), "reference": reference, "mode": "Test", "status": self.wallet_status,
            "currency": currency,
            "customer": {"email": email, "externalId": external_id, "name": name},
            "fundingAccount": {"accountName": name, "accounts": [
                {"bankCode": "035", "bankName": "Wema Bank", "accountNumber": "7000000001", "accountName": name}
            ], "identityType": identity_type, "gateway": "monnify"},
            "balance": {"available": 0, "inTransit": 0},
        }
        self.wallets[reference] = wallet
        self.idempotency[idempotency_key] = wallet
        return wallet

    def get_wallet(self, reference):
        self._record("get_wallet", reference=reference)
        if reference not in self.wallets:
            raise _not_found()
        wallet = dict(self.wallets[reference])
        available, in_transit = self.balances.get(reference, (0, 0))
        wallet["balance"] = {"available": available, "inTransit": in_transit}
        return wallet

    def list_wallet_transactions(self, reference, page=1, page_size=50):
        self._record("list_wallet_transactions", reference=reference, page=page)
        if reference not in self.wallets and reference not in self.statements:
            raise _not_found()
        entries = self.statements.get(reference, [])  # newest first, like HePaid
        start = (page - 1) * page_size
        return {"items": entries[start:start + page_size], "page": page, "pageSize": page_size,
                "totalCount": len(entries)}

    def add_statement_entry(self, wallet_reference, *, type_="TopUp", reference=None, amount, fee=0,
                            created_at="2026-12-15T09:00:00+00:00"):
        entry = {"id": str(uuid.uuid4()), "type": type_, "amount": amount, "fee": fee, "balanceAfter": 0,
                 "description": "Bank transfer", "reference": reference or f"va-MNFY-{uuid.uuid4().hex[:10]}",
                 "createdAt": created_at, "sender": None}
        self.statements.setdefault(wallet_reference, []).insert(0, entry)
        return entry

    def get_balances(self):
        self._record("get_balances")
        return [dict(self.org_balance)]

    def credit_wallet(self, *, wallet_reference, reference, amount, narration, currency="NGN"):
        self._record("credit_wallet", wallet_reference=wallet_reference, reference=reference, amount=amount)
        if reference in self.idempotency:
            return self.idempotency[reference]
        if wallet_reference not in self.wallets:
            raise HePaidRequestError("No wallet.", status=422, code="wallet_not_found")
        self.add_statement_entry(wallet_reference, type_="Credit", reference=reference, amount=amount)
        credit = {"id": str(uuid.uuid4()), "reference": reference, "wallet": wallet_reference,
                  "sourceWallet": None, "amount": amount, "currency": currency, "narration": narration}
        self.idempotency[reference] = credit
        return credit

    # --- transfers ---------------------------------------------------------------
    def create_transfer(self, *, reference, amount, narration, recipient, source_wallet, currency="NGN"):
        body = {"amount": amount, "narration": narration, "recipient": recipient,
                "source_wallet": source_wallet, "currency": currency}
        self._record("create_transfer", reference=reference, **body)
        if reference in self.transfers:  # same Idempotency-Key (= reference)
            if self.transfer_bodies[reference] != body:
                raise HePaidRequestError("Key reused with a different body.", status=422,
                                         code="idempotency_key_reused")
            return dict(self.transfers[reference])
        transfer = {
            "id": str(uuid.uuid4()), "reference": reference, "sourceWallet": source_wallet, "mode": "Test",
            "status": self.next_transfer_status, "amount": amount, "currency": currency, "fee": self.transfer_fee,
            "recipient": recipient, "narration": narration, "failureReason": None,
        }
        self.transfers[reference] = transfer
        self.transfer_bodies[reference] = body
        if self.lose_next_transfer_response:
            self.lose_next_transfer_response = False
            raise HePaidUnavailable("HePaid timed out on POST /transfers")
        return dict(transfer)

    def get_transfer(self, reference):
        self._record("get_transfer", reference=reference)
        if reference not in self.transfers:
            raise _not_found()
        return dict(self.transfers[reference])

    # --- test helpers ---------------------------------------------------------------
    def set_transfer(self, reference, status, failure_reason=None, fee=None):
        self.transfers[reference]["status"] = status
        self.transfers[reference]["failureReason"] = failure_reason
        if fee is not None:
            self.transfers[reference]["fee"] = fee
        return dict(self.transfers[reference])

    @property
    def transfers_created(self):
        return len(self.transfers)
