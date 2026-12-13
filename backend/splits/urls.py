from django.urls import path
from rest_framework.routers import DefaultRouter

from .views import PayCycleViewSet, SplitNowView

router = DefaultRouter(trailing_slash=True)
router.include_root_view = False
router.register("cycles", PayCycleViewSet, basename="cycle")

urlpatterns = [path("splits/run/", SplitNowView.as_view(), name="split-now"), *router.urls]
