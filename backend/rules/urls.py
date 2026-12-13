from rest_framework.routers import DefaultRouter

from .views import SplitRuleViewSet

router = DefaultRouter(trailing_slash=True)
router.include_root_view = False
router.register("rules", SplitRuleViewSet, basename="rule")

urlpatterns = router.urls
