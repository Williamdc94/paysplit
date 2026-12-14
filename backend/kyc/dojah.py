"""Thin Dojah client (KYC). Docs: https://docs.dojah.io
Headers: AppId + Authorization (raw secret key, no "Bearer"). Responses carry an `entity` object.
BVN/NIN values travel in query strings for lookups, so nothing here logs URLs or params."""

import re

import requests
from django.conf import settings

RETRYABLE_STATUSES = {408, 424, 429, 500, 502, 503, 504}


class DojahError(Exception):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class DojahUnavailable(DojahError):
    """Timeout / provider down / rate limited: try again later."""


class DojahNotFound(DojahError):
    """No record for that BVN/NIN."""


class DojahNotConfigured(DojahError):
    pass


class DojahClient:
    def __init__(self, base_url, app_id, secret_key, timeout=30, session=None):
        if not base_url or not app_id or not secret_key:
            raise DojahNotConfigured("DOJAH_BASE_URL, DOJAH_APP_ID and DOJAH_SECRET_KEY must be set.")
        self.base_url = base_url.rstrip("/")
        self._app_id = app_id
        self._secret_key = secret_key
        self.timeout = timeout
        self.session = session or requests.Session()

    def _request(self, method, path, *, params=None, json=None) -> dict:
        headers = {"AppId": self._app_id, "Authorization": self._secret_key, "Accept": "application/json"}
        try:
            response = self.session.request(method, f"{self.base_url}{path}", params=params, json=json,
                                            headers=headers, timeout=self.timeout)
        except requests.Timeout as exc:
            raise DojahUnavailable("Identity provider timed out.") from exc
        except requests.RequestException as exc:
            raise DojahUnavailable(f"Could not reach identity provider ({type(exc).__name__}).") from exc

        try:
            body = response.json()
        except ValueError:
            body = {}
        status = response.status_code
        if status in RETRYABLE_STATUSES:
            raise DojahUnavailable(f"Identity provider unavailable ({status}).", status=status)
        error_text = str(body.get("error") or "") if isinstance(body, dict) else ""
        if status == 404 or (status == 400 and "not found" in error_text.lower()):
            raise DojahNotFound("No identity record was found for that number.", status=status)
        if status >= 400:
            raise DojahError(f"Identity provider rejected the request ({status}). {error_text}".strip(),
                             status=status)
        entity = body.get("entity") if isinstance(body, dict) else None
        if not isinstance(entity, dict):
            raise DojahError("Unexpected response from identity provider.", status=status)
        return entity

    def lookup_bvn(self, bvn):
        """BVN record (name, DOB). We match the profile against it ourselves, as for NIN."""
        return self._request("GET", "/api/v1/kyc/bvn/full", params={"bvn": bvn})

    def lookup_nin(self, nin):
        return self._request("GET", "/api/v1/kyc/nin", params={"nin": nin})

    def verify_bvn_selfie(self, bvn, selfie_image, threshold):
        return self._request("POST", "/api/v1/kyc/bvn/verify",
                             json={"bvn": bvn, "selfie_image": selfie_image, "threshold": threshold})

    def verify_nin_selfie(self, nin, selfie_image, threshold):
        return self._request("POST", "/api/v1/kyc/nin/verify",
                             json={"nin": nin, "selfie_image": selfie_image, "threshold": threshold})

    def liveness(self, image):
        return self._request("POST", "/api/v1/ml/liveness", json={"image": image})


def safe_error(exc) -> str:
    """Exception text for logs with any long digit runs (BVN, NIN, phone numbers) masked."""
    text = re.sub(r"\d{7,}", lambda m: m.group()[:3] + "*" * (len(m.group()) - 5) + m.group()[-2:], str(exc))
    return f"{type(exc).__name__} (status={getattr(exc, 'status', None)}): {text[:300]}"


def get_client() -> DojahClient:
    return DojahClient(settings.DOJAH_BASE_URL, settings.DOJAH_APP_ID, settings.DOJAH_SECRET_KEY,
                       timeout=settings.DOJAH_TIMEOUT)
