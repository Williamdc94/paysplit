"""HePaid webhook signature: header `HePaid-Signature: t=<unix>,v1=<hex>`,
v1 = HMAC-SHA256(key=full whsec_ secret, msg=f"{t}." + raw_body), compared in constant time."""

import hashlib
import hmac
import time

TOLERANCE_SECONDS = 300


class InvalidSignature(Exception):
    pass


def compute_signature(secret: str, timestamp: int | str, raw_body: bytes) -> str:
    message = f"{timestamp}.".encode() + raw_body
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def verify_signature(secret: str, header: str, raw_body: bytes, now: float | None = None) -> None:
    if not secret:
        raise InvalidSignature("Webhook secret is not configured.")
    if not header:
        raise InvalidSignature("Missing signature header.")
    timestamp, candidates = None, []
    for part in header.split(","):
        key, _, value = part.strip().partition("=")
        if key == "t":
            timestamp = value
        elif key == "v1" and value:
            candidates.append(value)
    if not timestamp or not timestamp.isdigit() or not candidates:
        raise InvalidSignature("Malformed signature header.")
    now = time.time() if now is None else now
    if abs(now - int(timestamp)) > TOLERANCE_SECONDS:
        raise InvalidSignature("Signature timestamp outside the allowed window.")
    expected = compute_signature(secret, timestamp, raw_body)
    if not any(hmac.compare_digest(expected, c) for c in candidates):
        raise InvalidSignature("Signature mismatch.")
