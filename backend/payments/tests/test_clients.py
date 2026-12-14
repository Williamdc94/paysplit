"""The real HTTP clients, against a stub session (no network)."""

import pytest
import requests

from kyc.dojah import DojahClient, DojahError, DojahNotFound, DojahUnavailable
from payments.hepaid import HePaidClient, HePaidNotConfigured, HePaidRequestError, HePaidUnavailable


class StubResponse:
    def __init__(self, status, body):
        self.status_code, self._body = status, body
        self.ok = 200 <= status < 300

    def json(self):
        if isinstance(self._body, Exception):
            raise self._body
        return self._body


class StubSession:
    def __init__(self, response=None, exc=None):
        self.response, self.exc, self.calls = response, exc, []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        if self.exc:
            raise self.exc
        return self.response


def hepaid(response=None, exc=None):
    session = StubSession(response, exc)
    return HePaidClient("https://hp.test/v1", "hp_test_sk_x", session=session), session


def test_success_returns_data_and_sends_auth_and_idempotency_headers():
    client, session = hepaid(StubResponse(200, {"success": True, "data": {"status": "Pending"}, "error": None}))
    data = client.create_transfer(reference="ps-abc-001", amount=100_00, narration="n",
                                  recipient={"bankCode": "058"}, source_wallet="psw-1")
    assert data == {"status": "Pending"}
    method, url, kwargs = session.calls[0]
    assert (method, url) == ("POST", "https://hp.test/v1/transfers")
    assert kwargs["headers"]["Authorization"] == "Bearer hp_test_sk_x"
    assert kwargs["headers"]["Idempotency-Key"] == "ps-abc-001"
    assert kwargs["json"]["reference"] == "ps-abc-001" and kwargs["json"]["sourceWallet"] == "psw-1"
    assert kwargs["timeout"]


@pytest.mark.parametrize("response, exc", [
    (StubResponse(500, {"success": False, "error": {"code": "internal_error"}}), None),
    (StubResponse(502, ValueError("html")), None),
    (StubResponse(429, {"success": False, "error": {"code": "rate_limited"}}), None),
    (StubResponse(409, {"success": False, "error": {"code": "idempotency_in_progress", "message": "busy"}}), None),
    (None, requests.Timeout("read timeout")),
    (None, requests.ConnectionError("reset")),
])
def test_unknown_outcomes_are_unavailable(response, exc):
    client, _ = hepaid(response, exc)
    with pytest.raises(HePaidUnavailable):
        client.get_transfer("ps-abc-001")


def test_definitive_4xx_carries_code():
    client, _ = hepaid(StubResponse(422, {"success": False, "data": None, "error": {
        "code": "insufficient_balance", "message": "Amount plus fee exceeds available.", "details": None}}))
    with pytest.raises(HePaidRequestError) as info:
        client.create_transfer(reference="r", amount=1, narration="n", recipient={}, source_wallet="w")
    assert info.value.code == "insufficient_balance" and info.value.status == 422


def test_get_requests_send_no_idempotency_key():
    client, session = hepaid(StubResponse(200, {"success": True, "data": []}))
    client.list_banks()
    assert "Idempotency-Key" not in session.calls[0][2]["headers"]
    assert session.calls[0][2]["params"] == {"currency": "NGN"}


def test_missing_config_fails_fast():
    with pytest.raises(HePaidNotConfigured):
        HePaidClient("", "")


# --- Dojah ---------------------------------------------------------------------------

def dojah(response=None, exc=None):
    session = StubSession(response, exc)
    return DojahClient("https://sandbox.dojah.test", "app-1", "sk-1", session=session), session


def test_dojah_headers_have_no_bearer_prefix():
    client, session = dojah(StubResponse(200, {"entity": {"first_name": "John"}}))
    assert client.lookup_bvn("22222222222") == {"first_name": "John"}
    assert session.calls[0][1].endswith("/api/v1/kyc/bvn/full")
    headers = session.calls[0][2]["headers"]
    assert headers["Authorization"] == "sk-1" and headers["AppId"] == "app-1"


@pytest.mark.parametrize("status, body, exc_type", [
    (404, {}, DojahNotFound),
    (400, {"error": "BVN not found"}, DojahNotFound),
    (424, {}, DojahUnavailable),
    (429, {}, DojahUnavailable),
    (401, {"error": "bad key"}, DojahError),
    (200, {"no_entity": True}, DojahError),
])
def test_dojah_errors(status, body, exc_type):
    client, _ = dojah(StubResponse(status, body))
    with pytest.raises(exc_type):
        client.lookup_nin("70123456789")


def test_dojah_errors_never_leak_the_identity_number():
    client, _ = dojah(exc=requests.ConnectionError("https://sandbox.dojah.test/api/v1/kyc/bvn?bvn=22222222222"))
    with pytest.raises(DojahUnavailable) as info:
        client.lookup_bvn("22222222222")
    assert "22222222222" not in str(info.value)


def test_safe_error_masks_identity_numbers():
    from kyc.dojah import DojahError, safe_error
    text = safe_error(DojahError("Identity provider rejected the request (400). BVN 22222222222 invalid", status=400))
    assert "22222222222" not in text and "222******22" in text and "status=400" in text
