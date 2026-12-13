from django.contrib import admin
from django.urls import include, path

from core.views import health

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/health/", health, name="health"),
    path("api/auth/", include("accounts.urls")),
    path("api/", include("wallets.urls")),
    path("api/", include("beneficiaries.urls")),
    path("api/", include("rules.urls")),
    path("api/", include("splits.urls")),
    path("api/", include("ledger.urls")),
    path("api/", include("notifications.urls")),
    path("api/kyc/", include("kyc.urls")),
    path("", include("payments.urls")),
]
