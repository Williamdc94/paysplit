import time

import pytest

from payments.signature import InvalidSignature, compute_signature, verify_signature

SECRET = "whsec_abc123"
BODY = b'{"id":"evt_1","type":"ping"}'


def header(t, body=BODY, secret=SECRET):
    return f"t={t},v1={compute_signature(secret, t, body)}"


def test_valid_signature_passes():
    now = int(time.time())
    verify_signature(SECRET, header(now), BODY, now=now)


def test_known_vector():
    # HMAC-SHA256 over "{t}.{raw_body}" with the FULL whsec_ secret as key.
    import hashlib
    import hmac

    expected = hmac.new(b"whsec_abc123", b"1700000000." + BODY, hashlib.sha256).hexdigest()
    assert compute_signature(SECRET, 1700000000, BODY) == expected


@pytest.mark.parametrize(
    "make_header, body",
    [
        (lambda t: header(t, secret="whsec_wrong"), BODY),  # wrong secret
        (lambda t: header(t), BODY + b" "),  # body altered (even whitespace)
        (lambda t: header(t - 301), BODY),  # older than 5 minutes
        (lambda t: header(t + 301), BODY),  # too far in the future
        (lambda t: "", BODY),
        (lambda t: f"t={t}", BODY),
        (lambda t: f"v1={compute_signature(SECRET, t, BODY)}", BODY),
        (lambda t: f"t=abc,v1={compute_signature(SECRET, t, BODY)}", BODY),
    ],
)
def test_invalid_signatures_rejected(make_header, body):
    now = int(time.time())
    with pytest.raises(InvalidSignature):
        verify_signature(SECRET, make_header(now), body, now=now)


def test_unset_secret_rejects_everything():
    now = int(time.time())
    with pytest.raises(InvalidSignature):
        verify_signature("", header(now), BODY, now=now)


def test_any_matching_v1_is_accepted():
    now = int(time.time())
    good = compute_signature(SECRET, now, BODY)
    verify_signature(SECRET, f"t={now},v1=deadbeef,v1={good}", BODY, now=now)
