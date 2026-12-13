from rest_framework.routers import DefaultRouter

from .views import BeneficiaryViewSet

router = DefaultRouter(trailing_slash=True)
router.include_root_view = False
router.register("beneficiaries", BeneficiaryViewSet, basename="beneficiary")

urlpatterns = router.urls
