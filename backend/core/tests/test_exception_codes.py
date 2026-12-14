import pytest

from conftest import make_user

pytestmark = pytest.mark.django_db


def test_unverified_login_carries_a_code(api):
    make_user(email="new@example.com", password="Salary-Split-2026!", verified=False)
    r = api.post("/api/auth/login/", {"email": "new@example.com", "password": "Salary-Split-2026!"}, format="json")
    assert r.status_code == 403
    assert r.data["code"] == "email_not_verified"


def test_unauthenticated_carries_a_code(api):
    r = api.get("/api/auth/me/")
    assert r.status_code == 401 and r.data["code"] == "not_authenticated"


def test_field_errors_are_unchanged(api):
    r = api.post("/api/auth/register/", {}, format="json")
    assert r.status_code == 400 and "email" in r.data and "code" not in r.data
