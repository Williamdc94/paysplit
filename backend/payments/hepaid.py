"""Thin HePaid API client. Docs: https://hepaid-docs.tobee.dev/

Error model (what callers must branch on):
- HePaidUnavailable: the outcome is UNKNOWN or the call can be retried later
  (timeout, connection error, 5xx, 429, idempotency_in_progress). For a transfer this means
  "look it up with get_transfer before doing anything else".
- HePaidRequestError: HePaid answered with a definitive 4xx. HePaid stores 4xx answers against the
  Idempotency-Key, so repeating the same request returns the same error.
"""

import logging

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

RETRYABLE_CODES = {"idempotency_in_progress", "rate_limited", "wallet_in_progress", "gateway_unavailable"}


class HePaidError(Exception):
    def __init__(self, message, *, status=None, code=None, details=None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.details = details


class HePaidUnavailable(HePaidError):
    """Timeout / network / 5xx / 429: outcome unknown, safe to retry with the SAME key later."""


class HePaidRequestError(HePaidError):
    """A definitive 4xx answer from HePaid."""


class HePaidNotConfigured(HePaidError):
    pass


class HePaidClient:
    def __init__(self, base_url, secret_key, timeout=(5, 15), session=None):
        if not base_url or not secret_key:
            raise HePaidNotConfigured("HEPAID_BASE_URL and HEPAID_SECRET_KEY must be set.")
        self.base_url = base_url.rstrip("/")
        self._secret_key = secret_key
        self.timeout = timeout
        self.session = session or requests.Session()

    # --- transport ---------------------------------------------------------------

    def _request(self, method, path, *, params=None, json=None, idempotency_key=None):
        headers = {"Authorization": f"Bearer {self._secret_key}", "Accept": "application/json"}
        if json is not None:
            headers["Content-Type"] = "application/json"
        if idempotency_key is not None:
            headers["Idempotency-Key"] = idempotency_key
        url = f"{self.base_url}{path}"
        try:
            response = self.session.request(method, url, params=params, json=json, headers=headers,
                                            timeout=self.timeout)
        except requests.Timeout as exc:
            raise HePaidUnavailable(f"HePaid timed out on {method} {path}") from exc
        except requests.RequestException as exc:
            raise HePaidUnavailable(f"Could not reach HePaid on {method} {path}: {type(exc).__name__}") from exc

        try:
            body = response.json()
        except ValueError:
            body = None

        if response.status_code >= 500 or response.status_code == 429:
            code = (body or {}).get("error", {}).get("code") if isinstance(body, dict) else None
            raise HePaidUnavailable(f"HePaid {response.status_code} on {method} {path}",
                                    status=response.status_code, code=code)
        if not isinstance(body, dict):
            raise HePaidUnavailable(f"HePaid returned a non-JSON {response.status_code} on {method} {path}",
                                    status=response.status_code)
        if response.ok and body.get("success"):
            return body.get("data")

        error = body.get("error") or {}
        code = error.get("code")
        message = error.get("message") or f"HePaid {response.status_code}"
        exc_class = HePaidUnavailable if code in RETRYABLE_CODES else HePaidRequestError
        raise exc_class(message, status=response.status_code, code=code, details=error.get("details"))

    # --- endpoints ---------------------------------------------------------------

    def list_banks(self, currency="NGN"):
        return self._request("GET", "/banks", params={"currency": currency})

    def resolve_account(self, bank_code, account_number, currency="NGN"):
        return self._request("GET", "/banks/resolve",
                             params={"currency": currency, "bankCode": bank_code, "accountNumber": account_number})

    def create_wallet(self, *, reference, email, external_id, name, identity_type, identity_number,
                      idempotency_key, currency="NGN"):
        body = {
            "reference": reference,
            "customer": {"email": email, "externalId": external_id, "name": name},
            "identity": {"type": identity_type, "number": identity_number},
            "currency": currency,
        }
        return self._request("POST", "/wallets", json=body, idempotency_key=idempotency_key)

    def get_wallet(self, reference):
        return self._request("GET", f"/wallets/{reference}")

    def list_wallet_transactions(self, reference, page=1, page_size=50):
        """The wallet's statement, newest first: {items, page, pageSize, totalCount}."""
        return self._request("GET", f"/wallets/{reference}/transactions",
                             params={"page": page, "pageSize": page_size})

    def get_balances(self):
        """Organization balances, one per currency: [{currency, mode, available, inTransit}]."""
        return self._request("GET", "/balances")

    def credit_wallet(self, *, wallet_reference, reference, amount, narration, currency="NGN"):
        body = {"reference": reference, "narration": narration, "amount": amount, "currency": currency}
        return self._request("POST", f"/wallets/{wallet_reference}/credits", json=body, idempotency_key=reference)

    def create_transfer(self, *, reference, amount, narration, recipient, source_wallet, currency="NGN"):
        """reference doubles as the Idempotency-Key: a retry can never create a second transfer."""
        body = {
            "reference": reference,
            "narration": narration,
            "amount": amount,
            "currency": currency,
            "recipient": recipient,
            "sourceWallet": source_wallet,
        }
        return self._request("POST", "/transfers", json=body, idempotency_key=reference)

    def get_transfer(self, reference):
        return self._request("GET", f"/transfers/{reference}")


def get_client() -> HePaidClient:
    """Factory used everywhere; tests replace it with a fake."""
    return HePaidClient(settings.HEPAID_BASE_URL, settings.HEPAID_SECRET_KEY,
                        timeout=(settings.HEPAID_CONNECT_TIMEOUT, settings.HEPAID_READ_TIMEOUT))
