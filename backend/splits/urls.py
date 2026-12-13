from rest_framework.routers import DefaultRouter

from .views import PayCycleViewSet

router = DefaultRouter(trailing_slash=True)
router.include_root_view = False
router.register("cycles", PayCycleViewSet, basename="cycle")

urlpatterns = router.urls
