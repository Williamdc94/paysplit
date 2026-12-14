from django.urls import path

from . import views

urlpatterns = [
    path("webhooks/hepaid/", views.hepaid_webhook, name="hepaid-webhook"),
    path("internal/cron/", views.CronView.as_view(), name="cron"),
    path("api/banks/", views.BanksView.as_view(), name="banks"),
    path("api/banks/resolve/", views.ResolveAccountView.as_view(), name="banks-resolve"),
    path("api/collection-account/", views.CollectionAccountView.as_view(), name="collection-account"),
]
