from django.urls import path

from . import views

urlpatterns = [
    path("", views.KycStatusView.as_view(), name="kyc-status"),
    path("profile/", views.ProfileView.as_view(), name="kyc-profile"),
    path("identity/", views.IdentityView.as_view(), name="kyc-identity"),
    path("biometrics/", views.BiometricsView.as_view(), name="kyc-biometrics"),
    path("collection-account/", views.CollectionAccountRetryView.as_view(), name="kyc-collection-account"),
]
